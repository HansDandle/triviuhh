#!/usr/bin/env python3
"""
triviuhh.py — Triviuhh production server
HTTP + WebSocket on a single port via aiohttp.

Deploy to Render.com (or Railway / Fly.io):
  - Set PORT env var (platform does this automatically)
  - Render sets RENDER_EXTERNAL_URL automatically → correct wss:// URL for players
  - Local fallback: auto-detects LAN IP
"""

import asyncio
import csv
import json
import os
import random
import re
import socket
import sys
import time

import aiohttp
from aiohttp import web
import pyqrcode
from unidecode import unidecode
import difflib


# ── Helpers ───────────────────────────────────────────────────────────────────────────────────

def unidecode_allcaps_shorten32(s):
    tmp = unidecode(s)
    return tmp[:min(len(tmp), 32)].upper()


def is_too_close(lie, answer):
    """Return True if lie is too similar to the real answer (both already normalised)."""
    if not lie or not answer:
        return False
    # Substring in either direction (catches RICHTER ⊂ RICHTER SCALE)
    if lie in answer or answer in lie:
        return True
    # Word-set overlap ≥80 %
    lie_words = set(lie.split())
    ans_words = set(answer.split())
    if lie_words and ans_words:
        overlap = len(lie_words & ans_words)
        if overlap / min(len(lie_words), len(ans_words)) >= 0.8:
            return True
    # Character-level similarity ≥75 %
    if difflib.SequenceMatcher(None, lie, answer).ratio() >= 0.75:
        return True
    return False


HOUSE_LIES = [
    # Places
    "TIMBUKTU", "VLADIVOSTOK", "PATAGONIA", "KATHMANDU", "DJIBOUTI",
    "LIECHTENSTEIN", "ANDORRA", "TUVALU", "SAN MARINO", "VANUATU",
    "SURINAME", "BURKINA FASO", "KYRGYZSTAN", "CAPE VERDE",
    "TIERRA DEL FUEGO", "LAKE TITICACA", "MOUNT EREBUS", "THE MALDIVES",
    "BORA BORA", "ZANZIBAR", "OUAGADOUGOU", "ULAANBAATAR", "ANTANANARIVO",
    # Animals
    "PANGOLIN", "TAPIR", "NARWHAL", "AXOLOTL", "CAPYBARA",
    "KINKAJOU", "WOMBAT", "BINTURONG", "FOSSA", "QUOKKA",
    "NUMBAT", "BLOBFISH", "DUGONG", "SAIGA", "OKAPI",
    "GERENUK", "IRRAWADDY DOLPHIN", "PATAGONIAN MARA", "SHOEBILL",
    # People / titles
    "ST. GENEVIEVE", "CORNELIUS FUDGE", "ARCHIBALD FINCH",
    "BEAUREGARD SUMP", "NIGEL FARRELLY", "PEPIN THE SHORT",
    "CHARLES THE FAT", "LOUIS THE PIOUS", "MITHRIDATES", "ELAGABALUS",
    "VESPASIAN", "CARACALLA", "VERCINGETORIX",
    # Science-y / Latin-y
    "PHLOGISTON", "ECTOPLASM", "MYCELIUM", "BORBORYGMUS",
    "PETRICHOR", "PAREIDOLIA", "PROPRIOCEPTION", "LUMINIFEROUS AETHER",
    "THE PLANCK CONSTANT", "DARK ENERGY", "ABSQUATULATE",
    # Nonsense / funny
    "FUDGENUTS", "SNOODLEBERRY", "THE GRAND WAZOO", "BUMBERSHOOT",
    "FLIBBERTIGIBBET", "KERFUFFLE", "NINCOMPOOP", "SKEDADDLE",
    "BUMFUZZLE", "LOLLYGAG", "SCALAWAG", "RAPSCALLION",
    "WHIPPERSNAPPER", "POPINJAY", "CODSWALLOP", "BALDERDASH",
    "TOMMYROT", "POPPYCOCK", "HOGWASH", "MALARKEY",
    # Rude / funny proper nouns
    "SATAN'S ARMPIT", "LORD DAMPNUT", "SIR REGINALD POOPINGTON",
    "DINGLEBERRY FALLS", "INTERCOURSE PA", "DILDO NEWFOUNDLAND",
    "BASTARD NORWAY", "TWATT ORKNEY",
    # Food / plants
    "WORCESTERSHIRE", "PUMPERNICKEL", "RUTABAGA", "KOHLRABI",
    "PERSIMMON", "KUMQUAT", "DRAGONFRUIT", "DURIAN", "RAMBUTAN",
    "QUINCE", "TAMARILLO", "ACKEE",
    # Rivers / geography
    "THE ORINOCO", "THE MEKONG", "THE LIMPOPO", "THE ZAMBEZI",
    "LAKE MALAWI", "THE TONLE SAP", "THE IRRAWADDY",
    # Convincing real answers
    "MOROCCO", "GREENLAND", "MOUNT COOK", "LAKE CONSTANCE",
    "THE ODER", "MOLDOVA", "TRANSNISTRIA",
    # Cryptid / mythical creature nonsense
    "BIGFOOT'S GOOCH", "UNICORN PUKE", "SASQUATCH'S BUNION",
    "MOTHMAN'S NEWSLETTER", "YETI'S ARMPIT", "DRAGON SNOT",
    "THE LOCH NESS MONSTER'S ELBOW", "CHUPACABRA'S TOENAIL",
    "WEREWOLF DANDRUFF", "GOBLIN SWEAT", "KRAKEN LEFTOVERS",
    "MERMAID DANDRUFF", "FAIRY ARMPIT", "GNOME SWEAT",
    "TROLL BUTTER", "ELF CHEESE", "CENTAUR DEODORANT",
    "MINOTAUR'S THERAPIST", "THE SPHINX'S KNEES", "DRAGON BUTTER",
    # Weird US places / states
    "KANSAS", "NEBRASKA", "DELAWARE", "WYOMING", "IDAHO",
    "MONTANA", "ARKANSAS", "NORTH DAKOTA", "MISSISSIPPI", "CONNECTICUT",
    "BORING OREGON", "NORMAL ILLINOIS", "NOTHING ARIZONA", "WHY ARIZONA",
    "HELL MICHIGAN", "CLIMAX MICHIGAN", "BLUE BALL OHIO",
    "EMBARRASS MINNESOTA", "SPREAD EAGLE WISCONSIN", "BATMAN TURKEY",
    # More odd animals
    "AYE-AYE", "PROBOSCIS MONKEY", "TARSIER", "KAKAPO", "HAGFISH",
    "MANTIS SHRIMP", "VAMPIRE SQUID", "GOBLIN SHARK", "DUMBO OCTOPUS",
    "PINK FAIRY ARMADILLO", "SATANIC LEAF-TAILED GECKO", "HELLBENDER",
    "NAKED MOLE RAT", "STAR-NOSED MOLE", "GLASS FROG",
    "PISTOL SHRIMP", "BARRELEYE FISH", "THORNY DEVIL",
    "FRILLED SHARK", "PLATYPUS", "TASMANIAN DEVIL",
    "PACU FISH", "HAIRY FROGFISH", "BURROWING OWL", "POTOO",
    # Gross / adventurous food
    "HAGGIS", "MARMITE", "VEGEMITE", "BLOOD PUDDING", "HEADCHEESE",
    "SCRAPPLE", "KNACKWURST", "COCK-A-LEEKIE", "STINKING BISHOP",
    "LIMBURGER", "LUTEFISK", "SURSTRÖMMING", "BALUT", "CENTURY EGG",
    "HÁKARL", "CASU MARZU", "MUKTUK", "SPOTTED DICK",
    "TOAD IN THE HOLE", "BUBBLE AND SQUEAK",
    # More nonsense words
    "CATTYWAMPUS", "SNICKERSNEE", "TARADIDDLE", "BLATHERSKITE",
    "SMELLFUNGUS", "FLAPDOODLE", "COLLYWOBBLES", "ARGLE-BARGLE",
    "CRAPULOUS", "SNOLLYGOSTER", "MUMBLETY-PEG", "GARDYLOO",
    "DISCOMBOBULATE", "MOLLYCODDLE", "BUMBLE-PUPPY", "LOLLIPOP HEAD",
    "SKULLDUGGERY", "TOMFOOLERY", "SHENANIGANS", "HOOTENANNY",
    # More science-y
    "QUANTUM ENTANGLEMENT", "THE HIGGS BOSON", "DARK MATTER",
    "SCHRÖDINGER'S CAT", "MAXWELL'S DEMON", "LAPLACE'S DEMON",
    "BOSE-EINSTEIN CONDENSATE", "MUON NEUTRINO", "SPAGHETTIFICATION",
    "QUANTUM TUNNELING", "HAWKING RADIATION", "THE PLANCK LENGTH",
    # More historical / silly names
    "THADDEUS QUIMBY", "IGNATIUS FARNSWORTH", "REGINALD SNODGRASS",
    "LORD HORATIO BUMBLECRUMB", "SIR CRISPIN WETHERBY",
    "PTOLEMY THE THUNDERER", "RAMESSES THE MEDIOCRE",
    "ARCHIBALD BUMBLETHWAITE", "RASPUTIN'S BEARD",
    "NAPOLEON'S HORSE", "ATTILA'S DENTIST", "VLAD'S MORTGAGE",
    "CLEOPATRA'S ELBOW", "GENGHIS KHAN'S ACCOUNTANT",
    "THADDEUS CORNWALL", "CORNELIUS SNODGRASS", "HUMPHREY BUMBLEFOOT",
    # Rude titles / fake officials
    "PROFESSOR PISSYPANTS", "DR. DINGUS", "CAPTAIN TURDBURGER",
    "ADMIRAL FARTSWORTH", "GENERAL ASSHOLE", "MAJOR WEDGIE",
    "BARON VON TAINT", "LORD BUMBLECROTCH", "SIR SHITSWORTH",
    "COLONEL MUSTARD'S GOOCH", "THE DUCHESS OF DINGUS",
    # Remote / tiny real places
    "BHUTAN", "NAURU", "PALAU", "KIRIBATI", "NIUE",
    "SVALBARD", "TRISTAN DA CUNHA", "PITCAIRN ISLAND",
    "TOKELAU", "BOUVET ISLAND", "JAN MAYEN", "THE AZORES",
    "FAROE ISLANDS", "ISLE OF MAN", "WALLIS AND FUTUNA",
    "SAINT PIERRE AND MIQUELON", "TURKS AND CAICOS",
    "DIEGO GARCIA", "HEARD ISLAND", "MACQUARIE ISLAND",
    # Delightfully mundane / absurd
    "SOME GUY NAMED DAVE", "GREG FROM ACCOUNTING", "A MEDIUM-SIZED ROCK",
    "THE SECOND SADDEST CLOWN", "YOUR MOM'S COUSIN", "FINLAND",
    "SIR LOIN OF BEEF", "MOIST TOWELETTE", "A FIRMLY-WORDED LETTER",
    "THE COLOR BEIGE", "TUESDAY", "SEVENTEEN", "THE VOID",
    "AGGRESSIVE VIBES", "THE THIRD OPTION", "A SENSIBLE HAT",
    "THE GHOST OF CHRISTMAS MEAT", "SOMEBODY ELSE'S PROBLEM",
    "AN UNREMARKABLE TUESDAY", "THE BEIGE AREA",
]


# ── Pictionary words ──────────────────────────────────────────────────────────
# Tiered so the host can dial difficulty from the lobby.

DRAW_WORDS = {
    'easy': [
        "CAT", "DOG", "HOUSE", "TREE", "SUN", "MOON", "STAR", "FISH", "BOAT",
        "CAR", "BIKE", "HAT", "SHOE", "BALL", "CAKE", "PIZZA", "APPLE",
        "BANANA", "CHAIR", "TABLE", "DOOR", "KEY", "CLOCK", "CUP", "SPOON",
        "BED", "BOOK", "PENCIL", "PHONE", "GLASSES", "UMBRELLA", "BALLOON",
        "SNOWMAN", "FLOWER", "BUTTERFLY", "BIRD", "SNAKE", "SPIDER", "BEE",
        "ELEPHANT", "GIRAFFE", "PENGUIN", "DUCK", "COW", "PIG", "HORSE",
        "SHEEP", "MOUSE", "RABBIT", "BEAR", "LION", "MONKEY", "OWL", "FROG",
        "TRAIN", "PLANE", "ROCKET", "BRIDGE", "CASTLE", "TENT", "LADDER",
        "GUITAR", "DRUM", "PIANO", "CANDLE", "PRESENT", "CROWN", "SWORD",
        "RAINBOW", "CLOUD", "MOUNTAIN", "ISLAND", "BEACH", "RIVER", "FIRE",
        "EYE", "HAND", "FOOT", "NOSE", "SMILE", "HEART", "GHOST", "ROBOT",
        "PIRATE", "WIZARD", "CLOWN", "ANGEL", "SANTA", "WITCH", "MERMAID",
        "TURTLE", "WHALE TAIL", "SNAIL", "WORM", "CRAB CLAW", "DINOSAUR EGG",
        "KITE", "SANDWICH", "HOT DOG", "COOKIE", "CARROT", "CORN", "GRAPES",
        "CHERRY", "EGG", "CHEESE", "BREAD", "MILK", "LOLLIPOP", "CUPCAKE",
        "TOOTHBRUSH", "COMB", "SOCK", "GLOVE", "SCARF", "BACKPACK", "WALLET",
        "LAMP", "COUCH", "WINDOW", "FENCE", "MAILBOX", "TRASH CAN", "BUCKET",
        "SHOVEL", "HAMMER", "SCISSORS", "PAINTBRUSH", "CRAYON", "MAGNET",
        "TRAFFIC LIGHT", "STOP SIGN", "BUS", "TRUCK", "SAILBOAT", "ANCHOR",
        "FLAG", "TROPHY", "MEDAL", "DICE", "YO-YO", "TEDDY BEAR", "SLIDE",
        "SWING", "SNOWFLAKE", "LIGHTNING", "PUDDLE", "LEAF", "ACORN",
        "PUMPKIN", "SKULL", "BONE", "TOOTH", "EAR", "MUSTACHE", "BEARD",
    ],
    'medium': [
        "LIGHTHOUSE", "WINDMILL", "TREEHOUSE", "SKATEBOARD", "HELICOPTER",
        "SUBMARINE", "TRACTOR", "AMBULANCE", "FIRE TRUCK", "HOT AIR BALLOON",
        "ROLLER COASTER", "FERRIS WHEEL", "TRAMPOLINE", "SWIMMING POOL",
        "CAMPFIRE", "PICNIC", "BARBECUE", "BIRTHDAY PARTY", "WEDDING",
        "HAIRCUT", "DENTIST", "TRAFFIC JAM", "SNOWBALL FIGHT", "SANDCASTLE",
        "TUG OF WAR", "HIDE AND SEEK", "KARAOKE", "YOGA", "MARATHON",
        "SCARECROW", "BEEHIVE", "ANTHILL", "COBWEB", "VOLCANO", "TORNADO",
        "EARTHQUAKE", "WATERFALL", "DESERT", "JUNGLE", "IGLOO", "CACTUS",
        "MUSHROOM", "PINEAPPLE", "WATERMELON", "POPCORN", "SPAGHETTI",
        "PANCAKES", "ICE CREAM CONE", "HAMBURGER", "TACO", "SUSHI", "DONUT",
        "TOASTER", "VACUUM CLEANER", "WASHING MACHINE", "MICROWAVE",
        "TELESCOPE", "MICROSCOPE", "BINOCULARS", "TYPEWRITER", "JUKEBOX",
        "OCTOPUS", "JELLYFISH", "SEAHORSE", "CRAB", "LOBSTER", "SHARK",
        "WHALE", "DOLPHIN", "PEACOCK", "FLAMINGO", "HEDGEHOG", "SLOTH",
        "KANGAROO", "CHAMELEON", "PORCUPINE", "WALRUS", "NARWHAL",
        "MUMMY", "VAMPIRE", "WEREWOLF", "DRAGON", "UNICORN", "DINOSAUR",
        "ASTRONAUT", "SCUBA DIVER", "FIREFIGHTER", "CHEF", "JUDGE", "NINJA",
        "COWBOY", "KNIGHT", "VIKING", "DETECTIVE", "MAGICIAN", "LIFEGUARD",
        "BUNK BED", "HAMMOCK", "WHEELBARROW", "SCOOTER", "MOTORCYCLE",
        "GARBAGE TRUCK", "SCHOOL BUS", "SPACESHIP", "UFO", "SATELLITE",
        "GOLF", "BOWLING", "FISHING", "SURFING", "SKIING", "JUGGLING",
        "SKYDIVING", "ARM WRESTLING", "LIMBO", "PIGGYBACK RIDE", "CARTWHEEL",
        "LEMONADE STAND", "GARAGE SALE", "CAR WASH", "DRIVE-THRU",
        "VENDING MACHINE", "ESCALATOR", "ELEVATOR", "REVOLVING DOOR",
        "PARACHUTE", "CATAPULT", "TREASURE MAP", "MESSAGE IN A BOTTLE",
        "GINGERBREAD MAN", "BIRDHOUSE", "DOGHOUSE", "FISHBOWL", "HAMSTER WHEEL",
        "BUBBLE BATH", "SHOWER", "SUNBURN", "SUNGLASSES", "FLIP FLOPS",
        "RUBBER DUCK", "PAPER AIRPLANE", "SPINNING TOP", "JACK IN THE BOX",
        "CHESS", "JIGSAW PUZZLE", "BASKETBALL HOOP", "BOXING GLOVES",
        "PLATYPUS", "ARMADILLO", "SKUNK", "RACCOON", "MOOSE", "BAT",
        "SCORPION", "STARFISH", "POLAR BEAR", "PANDA", "KOALA", "CAMEL",
        "ZOMBIE", "GENIE", "FAIRY", "TOOTH FAIRY", "EASTER BUNNY", "CUPID",
        "MAIL CARRIER", "PLUMBER", "SURGEON", "BALLERINA", "CHEERLEADER",
    ],
    'hard': [
        "AWKWARD SILENCE", "DEJA VU", "MIDLIFE CRISIS", "WRITERS BLOCK",
        "CABIN FEVER", "BRAIN FREEZE", "SUGAR RUSH", "FOOD COMA",
        "STAGE FRIGHT", "COLD FEET", "BUTTERFLIES IN STOMACH",
        "WALK OF SHAME", "BACKSEAT DRIVER", "COUCH POTATO", "EARLY BIRD",
        "NIGHT OWL", "SOCIAL BUTTERFLY", "BLACK SHEEP", "TEACHERS PET",
        "PENNY PINCHER", "DRAMA QUEEN", "SMOOTH TALKER", "PARTY POOPER",
        "SPOILER ALERT", "PLOT TWIST", "GROUP CHAT", "DOOM SCROLLING",
        "AUTOCORRECT FAIL", "WRONG NUMBER", "BAD WIFI", "LOW BATTERY",
        "SPAM EMAIL", "ONLINE SHOPPING", "IDENTITY THEFT", "TAX RETURN",
        "JURY DUTY", "PARALLEL PARKING", "SPEED DATING", "BLIND DATE",
        "FAMILY REUNION", "SURPRISE PARTY", "GROUP PHOTO", "SELFIE STICK",
        "TIME TRAVEL", "GRAVITY", "EVOLUTION", "PHOTOSYNTHESIS",
        "INFLATION", "GLOBAL WARMING", "RUSH HOUR", "JET LAG",
        "SLEEP WALKING", "SNORING", "HICCUPS", "SNEEZE", "ITCHY SWEATER",
        "STEPPING ON LEGO", "PAPER CUT", "BRAIN SURGERY", "ROCKET SCIENCE",
        "NEEDLE IN A HAYSTACK", "ELEPHANT IN THE ROOM", "RAINING CATS AND DOGS",
        "BREAK THE ICE", "SPILL THE BEANS", "COST AN ARM AND A LEG",
        "PIECE OF CAKE", "UNDER THE WEATHER", "BITE THE BULLET",
        "LET THE CAT OUT OF THE BAG", "BARKING UP THE WRONG TREE",
        "BURNING THE MIDNIGHT OIL", "KILLING TWO BIRDS WITH ONE STONE",
        "HOMESICK", "NOSTALGIA", "JEALOUSY", "PROCRASTINATION", "INSOMNIA",
        "HANGOVER", "MONDAY MORNING", "FRIDAY NIGHT", "SNOOZE BUTTON",
        "FIRST DAY OF SCHOOL", "JOB INTERVIEW", "PERFORMANCE REVIEW",
        "OFFICE PARTY", "VIDEO CALL", "YOU'RE ON MUTE", "REPLY ALL",
        "PASSWORD RESET", "SOFTWARE UPDATE", "BUFFERING", "CAPTCHA",
        "FOMO", "GHOSTING", "HUMBLEBRAG", "INFLUENCER", "UNBOXING VIDEO",
        "FOOD DELIVERY", "SELF CHECKOUT", "LOST LUGGAGE", "MIDDLE SEAT",
        "ROAD RAGE", "FLAT TIRE", "SPEEDING TICKET", "CHECK ENGINE LIGHT",
        "DAYLIGHT SAVING TIME", "LEAP YEAR", "BLUE MOON", "SOLAR ECLIPSE",
        "BLACK HOLE", "BIG BANG", "SUPPLY AND DEMAND", "DEMOCRACY",
        "WIN WIN", "DOUBLE TROUBLE", "SECOND OPINION", "PEER PRESSURE",
        "BEGINNERS LUCK", "SORE LOSER", "POKER FACE", "WHITE LIE",
        "HOLD YOUR HORSES", "ONCE IN A BLUE MOON", "HIT THE SACK",
        "BREAK A LEG", "CRY OVER SPILLED MILK", "CURIOSITY KILLED THE CAT",
        "WHEN PIGS FLY", "THE BALL IS IN YOUR COURT", "ON THIN ICE",
        "HEAD IN THE CLOUDS", "SPILL THE TEA", "JUMP THE GUN",
        "BEAT AROUND THE BUSH", "CUT CORNERS", "GO BACK TO THE DRAWING BOARD",
    ],
}

# Host screen PIN, checked server-side. Unset = no PIN (handy on a home LAN);
# always set it when the game is reachable from the internet.
HOST_PIN = os.environ.get('HOST_PIN', '').strip()

# Commands only an authenticated host screen may send.
HOST_ONLY = {
    'forcestart', 'pausegame', 'endgame', 'setrounds', 'markcorrect',
    'setmode', 'setteams', 'setdrawtime', 'setrevealtime', 'setdifficulty',
    'advancestate',
}

# Avatars players can pick on the join screen. Emoji only (no uploads: nothing
# to moderate on a projector). The server only accepts entries from this list.
AVATARS = [
    '🦊', '🐸', '🦖', '🐙', '🦄', '🐼', '🐯', '🦁', '🐵', '🐧', '🦉', '🐢',
    '🦀', '🐝', '🦋', '🐳', '🦈', '🐌', '🦥', '🦔', '🐶', '🐱', '🐷', '🐮',
    '🍕', '🌮', '🍩', '🍔', '🌶️', '🥑', '🍉', '🧀',
    '👽', '🤖', '👻', '🤠', '🧙', '🧛', '🥷', '🦸',
    '🎸', '🎲', '🚀', '⚡', '🔥', '🌵', '🍀', '💎',
]

TEAM_NAMES  = ['Red', 'Blue']
TEAM_COLORS = ['#f85149', '#58a6ff']

# ── Game data classes ─────────────────────────────────────────────────────────

class Question:
    def __init__(self, question, answer, author=None, flavor=None):
        self.question = question
        self.answer = answer
        self.author = author
        self.flavor = flavor
        self.lies = {}           # name → lie text
        self.choices = {}        # name → chosen answer
        self.likes = {}          # name → liked answer
        self.marked_correct = set()  # lie texts already marked correct (dedup)

    def __repr__(self):
        return json.dumps({'question': self.question, 'answer': self.answer})

    def remove_player(self, name):
        self.lies.pop(name, None)
        self.choices.pop(name, None)
        self.likes.pop(name, None)

    def get_player_info(self, name):
        return {
            'lie':    self.lies.get(name),
            'choice': self.choices.get(name),
            'likes':  self.likes.get(name),
        }

    def get_scoreorder(self):
        scoreorder = []
        seen = set()
        for lier, lie in self.lies.items():
            count = sum(1 for s, c in self.choices.items() if c == lie and s != lier)
            t = (lie, count)
            if count > 0 and t not in seen:
                seen.add(t)
                scoreorder.append(t)
        scoreorder.sort(key=lambda x: x[1], reverse=True)
        correct = sum(1 for c in self.choices.values() if c == self.answer)
        scoreorder.append((self.answer, correct))
        return scoreorder


class Player:
    def __init__(self, name):
        self.name = name
        self.correct = 0   # points for guessing right (or writing a marked-correct lie)
        self.fooled  = 0   # points for fooling other players
        self.likecount = 0
        self.drawpoints = 0   # points from the pictionary mode
        self.team = None      # None = no team, else index into TEAM_NAMES
        self.avatar = ''      # one of AVATARS ('' = none picked)

    @property
    def score(self):
        return self.correct + self.fooled + self.drawpoints

    def __repr__(self):
        return f'{self.name} ({self.score}pt)'

    def reset(self):
        self.correct = 0
        self.fooled  = 0
        self.likecount = 0
        self.drawpoints = 0
        # NB: team membership deliberately survives a reset so a group can
        # play several games back to back without re-picking sides.

    def get_info(self):
        return {'name': self.name, 'score': self.score,
                'correct': self.correct, 'fooled': self.fooled,
                'likecount': self.likecount, 'drawpoints': self.drawpoints,
                'team': self.team, 'avatar': self.avatar}


# ── Game ──────────────────────────────────────────────────────────────────────

class Game:
    def __init__(self):
        self.states = ['pregame', 'lietome', 'lieselection', 'scoring',
                       'drawing', 'drawreveal', 'finalscoring']
        self.state = 'pregame'
        self.mode = 'trivia'            # 'trivia' | 'draw'

        self.clients = []
        self.viewers = []               # every big screen (host + display)
        self.hosts = []                 # viewers that passed the PIN: may control the game
        self.players = {}               # ws → Player
        self.disconnected_players = {}  # name → Player
        self.stale_sockets = []         # replaced by a rejoin; closed by ws_handler

        self.questions = []
        self.cur_question = None
        self.currentlie = None
        self.scoreorder = []

        self.forcestart = False
        self.paused = False
        self.roundcount = 0
        self.questionsfilename = 'questions2.csv'
        self.t = time.time()

        # Teams
        self.teams_enabled = False
        self.team_points = [0, 0]       # points awarded straight to a team

        # Pictionary
        self.draw_words = []            # shuffled queue for this game
        self.draw_difficulty = 'medium'
        self.cur_word = None
        self.drawer_name = None
        self.strokes = []               # [{s:[[x,y],..], c:colour, w:width}]
        self.draw_result = None         # {'winner':str|None, 'word':str}
        self.drawer_rotation = []       # names already given a turn this game

        # Timings (seconds)
        self.questionsperround = 15
        self.lietime   = 60
        self.choicetime = 30
        self.scoretime  = 20
        self.drawtime   = 60
        self.drawrevealtime = 15

    def time(self):
        self.t = time.time()

    # ── Players ──────────────────────────────────────────────────────────────

    def add_player(self, client, name):
        name = name.strip()[:32]
        if not name:
            return False
        # Same name already connected: almost always the same phone after a
        # refresh, whose old socket the server hasn't noticed is dead yet
        # (heartbeat is 2 min). Hand the existing player over to the new
        # socket instead of silently rejecting the rejoin.
        for old_ws, p in list(self.players.items()):
            if p.name == name and old_ws is not client:
                self.players[client] = self.players.pop(old_ws)
                if old_ws in self.clients:
                    self.clients.remove(old_ws)
                self.stale_sockets.append(old_ws)
                print(f'{name} took over their old connection')
                return True
        if name in self.disconnected_players:
            self.players[client] = self.disconnected_players.pop(name)
            print(f'{name} reconnected')
        else:
            self.players[client] = Player(name)
            print(f'{name} joined')
        # Someone arriving after the teams were drawn goes to the short side.
        if self.teams_enabled and self.players[client].team is None:
            rosters = self.team_rosters()
            self.players[client].team = 0 if len(rosters[0]) <= len(rosters[1]) else 1
        return True

    def remove_player(self, client):
        self.clients.discard(client) if hasattr(self.clients, 'discard') else (
            self.clients.remove(client) if client in self.clients else None)
        if client in self.viewers:
            self.viewers.remove(client)
        if client in self.hosts:
            self.hosts.remove(client)
        if client in self.players:
            player = self.players.pop(client)
            # Always save mid-game (not just when they have points) so they can rejoin
            if self.state != 'pregame':
                self.disconnected_players[player.name] = player
                print(f'{player.name} disconnected mid-game — saved for rejoin')
            if self.cur_question:
                self.cur_question.remove_player(player.name)
            if not self.players and self.state != 'pregame':
                print('All players disconnected — game paused until someone rejoins')

    def get_player_by_name(self, name):
        return next((p for p in self.players.values() if p.name == name), None)

    # -- Teams ---------------------------------------------------------------

    def autosplit_teams(self):
        """Deal connected players alternately onto the two teams."""
        for i, p in enumerate(sorted(self.players.values(), key=lambda x: x.name)):
            p.team = i % 2
        print('Teams auto-split: ' + ', '.join(
            '%s->%s' % (p.name, TEAM_NAMES[p.team]) for p in self.players.values()))

    def clear_teams(self):
        for p in self.players.values():
            p.team = None
        self.team_points = [0, 0]

    def set_team(self, client, index):
        """A player picks their own side from the lobby."""
        if self.state != 'pregame' or client not in self.players:
            return False
        if index not in (0, 1):
            return False
        self.players[client].team = index
        return True

    def team_totals(self):
        """Team score = directly awarded points + every member's own score."""
        totals = list(self.team_points)
        for p in self.players.values():
            if p.team in (0, 1):
                totals[p.team] += p.score
        return totals

    def team_rosters(self):
        rosters = [[], []]
        for p in sorted(self.players.values(), key=lambda x: x.name):
            if p.team in (0, 1):
                rosters[p.team].append(p.name)
        return rosters

    def teams_playable(self):
        """Both sides need at least one player for team play to make sense."""
        return all(len(r) > 0 for r in self.team_rosters())

    # -- Pictionary ----------------------------------------------------------

    def load_draw_words(self):
        pool = list(DRAW_WORDS.get(self.draw_difficulty, DRAW_WORDS['medium']))
        random.shuffle(pool)
        self.draw_words = pool
        print('Loaded %d %s drawing words' % (len(pool), self.draw_difficulty))

    def pick_next_drawer(self):
        """Round-robin over players, alternating sides when teams are on."""
        names = sorted(p.name for p in self.players.values())
        if not names:
            return None
        if self.teams_enabled and self.teams_playable():
            # Whichever team drew last, the other team draws now.
            last = self.get_player_by_name(self.drawer_name)
            want = 1 - last.team if last and last.team in (0, 1) else 0
            rosters = self.team_rosters()
            pool = rosters[want] or rosters[1 - want]
        else:
            pool = names
        # Prefer someone who has not had a turn yet this game.
        fresh = [n for n in pool if n not in self.drawer_rotation]
        if not fresh:
            self.drawer_rotation = [n for n in self.drawer_rotation if n not in pool]
            fresh = pool
        choice = fresh[0]
        self.drawer_rotation.append(choice)
        return choice

    def load_next_word(self):
        self.time()
        if not self.draw_words:
            self.load_draw_words()
        self.cur_word = self.draw_words.pop(0)
        self.drawer_name = self.pick_next_drawer()
        self.strokes = []
        self.draw_result = None
        self.roundcount += 1
        print('Round %d: %s draws "%s"' % (self.roundcount, self.drawer_name, self.cur_word))

    def add_stroke(self, client, payload):
        """Accept and sanitise a stroke segment from the current drawer only."""
        if self.state != 'drawing' or client not in self.players:
            return False
        if self.players[client].name != self.drawer_name:
            return False
        try:
            seg = json.loads(payload)
        except (ValueError, TypeError):
            return False
        if not isinstance(seg, dict):
            return False
        pts = seg.get('s')
        if not isinstance(pts, list) or not pts:
            return False
        clean = []
        for pt in pts[:200]:
            if (isinstance(pt, list) and len(pt) == 2
                    and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                            for v in pt)):
                clean.append([round(min(1.0, max(0.0, float(pt[0]))), 4),
                              round(min(1.0, max(0.0, float(pt[1]))), 4)])
        if not clean:
            return False
        if len(self.strokes) >= 4000:   # bound memory on a very long scribble
            return False
        colour = seg.get('c')
        if not isinstance(colour, str) or not re.match(r'^#[0-9a-fA-F]{3,8}$', colour):
            colour = '#161b22'
        try:
            width = max(1.0, min(40.0, float(seg.get('w', 4))))
        except (ValueError, TypeError):
            width = 4.0
        # The shape of the pad the stroke was drawn on. Receivers letterbox
        # to this so a phone in any orientation still arrives undistorted.
        try:
            aspect = round(max(0.2, min(6.0, float(seg.get('a', 0) or 0))), 4)
        except (ValueError, TypeError):
            aspect = 0.0
        out = {'s': clean, 'c': colour, 'w': width}
        if aspect:
            out['a'] = aspect
        self.strokes.append(out)
        return True

    def clear_strokes(self, client):
        if self.state != 'drawing':
            return False
        is_drawer = (client in self.players
                     and self.players[client].name == self.drawer_name)
        if not is_drawer and client not in self.viewers:
            return False
        self.strokes = []
        return True

    def undo_stroke(self, client):
        if self.state != 'drawing' or client not in self.players:
            return False
        if self.players[client].name != self.drawer_name:
            return False
        if self.strokes:
            self.strokes.pop()
        return True

    def can_see_word(self, player):
        """Only the drawer and the team that is NOT guessing see the word.

        In team play the drawer draws for their own side, so their teammates
        are the guessers and must not see it. The opposing team is idle, so
        they get to watch the struggle knowing the answer, which is both how
        pictionary is normally played and much funnier. With teams off there
        is no idle side, so it is the drawer alone.
        """
        if player is None or self.drawer_name is None:
            return False
        if player.name == self.drawer_name:
            return True
        if not self.teams_enabled:
            return False
        drawer = self.get_player_by_name(self.drawer_name)
        if drawer is None or drawer.team not in (0, 1):
            return False
        return player.team in (0, 1) and player.team != drawer.team

    def guessing_team(self):
        """The team index currently guessing, i.e. the drawer's own side."""
        if not self.teams_enabled:
            return None
        drawer = self.get_player_by_name(self.drawer_name)
        if drawer is None or drawer.team not in (0, 1):
            return None
        return drawer.team

    def award_draw(self, target):
        """Score the round. target: GOT | player name | NONE.

        GOT means the guessing team got it. There is no choice of which team
        to award, because only the drawer's own side is guessing.
        """
        if self.state != 'drawing':
            return False
        drawer = self.get_player_by_name(self.drawer_name)
        winner = None
        if target == 'NONE':
            pass
        elif target == 'GOT' or (target in ('T0', 'T1') and self.teams_enabled):
            idx = self.guessing_team()
            if idx is None:
                return False
            self.team_points[idx] += 1
            winner = TEAM_NAMES[idx]
            print('Awarded point to team ' + winner)
        else:
            guesser = self.get_player_by_name(target)
            if not guesser:
                return False
            guesser.drawpoints += 1
            winner = guesser.name
            # The drawer shares the credit for getting the word across.
            if drawer and drawer.name != guesser.name:
                drawer.drawpoints += 1
            print('Awarded point to %s (and drawer %s)' % (winner, self.drawer_name))
        self.draw_result = {'winner': winner, 'word': self.cur_word,
                            'drawer': self.drawer_name}
        self.state = 'drawreveal'
        self.time()
        return True

    # ── Questions ─────────────────────────────────────────────────────────────

    def load_questions(self, filename=None):
        if filename:
            self.questionsfilename = filename
        with open(self.questionsfilename, 'r', encoding='utf-8') as f:
            first = f.readline()
            f.seek(0)
            is_csv = (self.questionsfilename.lower().endswith('.csv') or
                      (',' in first and 'Question' in first))
            if is_csv:
                for row in csv.DictReader(f):
                    q = row.get('Question') or row.get('question')
                    a = row.get('Answer') or row.get('answer')
                    if q and a:
                        self.questions.append(Question(
                            q, unidecode_allcaps_shorten32(a),
                            author=row.get('Category') or None,
                            flavor=row.get('Sub_Category') or None,
                        ))
            else:
                for line in f:
                    parts = line.strip().split('\t')
                    if len(parts) >= 2:
                        self.questions.append(Question(
                            parts[0], unidecode_allcaps_shorten32(parts[1]),
                            author=parts[2] if len(parts) > 2 else None,
                            flavor=parts[3] if len(parts) > 3 else None,
                        ))
        random.shuffle(self.questions)
        self.questionsperround = min(self.questionsperround, len(self.questions))
        print(f'Loaded {len(self.questions)} questions')

    def load_next_question(self):
        self.time()
        if not self.questions:
            self.reset()
        self.cur_question = self.questions.pop(0)
        # Pick a house lie that isn't too close to the real answer
        pool = list(HOUSE_LIES)
        random.shuffle(pool)
        for candidate in pool:
            normed = unidecode_allcaps_shorten32(candidate)
            if not is_too_close(normed, self.cur_question.answer):
                self.cur_question.lies['The House'] = normed
                break
        self.roundcount += 1
        self.currentlie = None
        self.scoreorder = []
        print(f'Question: {self.cur_question}')

    def reset(self):
        self.questions = []
        self.load_questions()
        for p in self.players.values():
            p.reset()
        # Players are kept by name so a phone that drops can rejoin with its
        # score intact. That must not leak into the NEXT game, so their
        # scores are zeroed here too (team membership deliberately survives).
        for p in self.disconnected_players.values():
            p.reset()
        self.roundcount = 0
        self.team_points = [0, 0]
        self.draw_words = []
        self.cur_word = None
        self.drawer_name = None
        self.strokes = []
        self.draw_result = None
        self.drawer_rotation = []

    # ── Scoring ───────────────────────────────────────────────────────────────

    def do_scoring(self):
        """Calculate and apply scores, then signal full reveal."""
        for chooser_name, choice in self.cur_question.choices.items():
            chooser = self.get_player_by_name(chooser_name)
            if choice == self.cur_question.answer:
                if chooser:
                    chooser.correct += 1
                print(f'{chooser_name} guessed correctly')
            for lier_name, lie in self.cur_question.lies.items():
                if lie == choice and lier_name != chooser_name:
                    lier = self.get_player_by_name(lier_name)
                    if lier:
                        lier.fooled += 1
                    print(f'{lier_name} fooled {chooser_name}')
        self.scoreorder = self.cur_question.get_scoreorder()
        self.currentlie = None  # show all answers at once in the reveal

    def lie_selection_received(self, client, selected):
        if self.state != 'lieselection':
            return False
        if client not in self.players:
            return False
        player = self.players[client]
        if player.name in self.cur_question.choices:
            return False
        if self.cur_question.lies.get(player.name) == selected:
            print(f'{player.name} tried to vote for their own lie')
            return False
        self.cur_question.choices[player.name] = selected
        print(f'{player.name} voted for: {selected}')
        return True

    def like_recieved(self, client, liked):
        if self.state != 'lieselection':
            return False
        if client not in self.players:
            return False
        player = self.players[client]
        if player.name in self.cur_question.likes:
            return False
        if self.cur_question.lies.get(player.name) == liked:
            return False
        self.cur_question.likes[player.name] = liked
        for lier_name, lie in self.cur_question.lies.items():
            if lie == liked and lier_name != player.name:
                lp = self.get_player_by_name(lier_name)
                if lp:
                    lp.likecount += 1
        return True

    # ── Game state ────────────────────────────────────────────────────────────

    def get_gamestate(self, show_word=False):
        """Build the broadcast payload.

        show_word gates the pictionary word: only the drawer and the host
        screen get it while drawing, or everyone once the round is revealed.
        """
        q = self.cur_question
        gs = {
            'state':         self.state,
            'players':       [],
            'question':      q.question        if q else '',
            'answer':        q.answer          if q else '',
            'author':       (q.author  or '')  if q else '',
            'flavor':       (q.flavor  or '')  if q else '',
            'house_lie':     q.lies.get('The House', '') if q else '',
            'currentlie':    self.currentlie,
            'phase_started': self.t,
            'round':        self.roundcount,
            'total_rounds': self.questionsperround,
            'paused':       self.paused,

            # Mode + teams
            'mode':           self.mode,
            'teams_enabled':  self.teams_enabled,
            'team_names':     TEAM_NAMES,
            'team_colors':    TEAM_COLORS,
            'team_totals':    self.team_totals(),
            'team_rosters':   self.team_rosters(),

            # Pictionary
            'drawer':          self.drawer_name,
            'draw_difficulty': self.draw_difficulty,
            'draw_time':       self.drawtime,
            'draw_reveal_time': self.drawrevealtime,
            'guessing_team':   self.guessing_team(),
            'word':            (self.cur_word or '') if show_word else '',
            'strokes':         self.strokes if self.state in ('drawing', 'drawreveal') else [],
            'draw_result':     self.draw_result,
        }
        gs['phase_duration'] = {
            'pregame':      0,
            'lietome':      self.lietime,
            'lieselection': self.choicetime,
            'scoring':      self.scoretime,
            'drawing':      self.drawtime,
            'drawreveal':   self.drawrevealtime,
            'finalscoring': self.scoretime * 2,
        }.get(self.state, 0)
        for p in sorted(self.players.values(), key=lambda x: (-x.score, x.name)):
            pi = p.get_info()
            if q:
                pi.update(q.get_player_info(p.name))
            gs['players'].append(pi)
        return gs

    # ── State machine ─────────────────────────────────────────────────────────

    def handle_state(self, state):
        if state in self.states:
            return getattr(self, f'_handle_{state}')()

    def _handle_pregame(self):
        if self.forcestart:
            self.forcestart = False
            if self.mode == 'draw':
                self.load_next_word()
                self.state = 'drawing'
            else:
                self.load_next_question()
                self.state = 'lietome'
            return 'all'

    def _handle_drawing(self):
        # The host normally ends this phase by awarding the point; the timer
        # is the backstop for when nobody gets it.
        if (time.time() - self.t) >= self.drawtime:
            self.draw_result = {'winner': None, 'word': self.cur_word,
                                'drawer': self.drawer_name}
            self.state = 'drawreveal'
            self.time()
            return 'all'

    def _handle_drawreveal(self):
        if (time.time() - self.t) >= self.drawrevealtime:
            if self.roundcount >= self.questionsperround:
                self.state = 'finalscoring'
            else:
                self.forcestart = True
                self.state = 'pregame'
            self.time()
            return 'all'

    def _handle_lietome(self):
        all_in = (len(self.players) > 0 and
                  all(p.name in self.cur_question.lies for p in self.players.values()))
        if all_in or (time.time() - self.t) >= self.lietime:
            self.time()
            self.state = 'lieselection'
            return 'all'

    def _handle_lieselection(self):
        all_voted = (len(self.players) > 0 and
                     len(self.cur_question.choices) >= len(self.players))
        if all_voted or (time.time() - self.t) >= self.choicetime:
            self.state = 'scoring'
            self.do_scoring()
            self.time()
            return 'all'

    def _handle_scoring(self):
        if (time.time() - self.t) >= self.scoretime:
            if self.roundcount >= self.questionsperround:
                self.state = 'finalscoring'
            else:
                self.forcestart = True
                self.state = 'pregame'
            self.time()
            return 'all'

    def _handle_finalscoring(self):
        if (time.time() - self.t) >= (2 * self.scoretime):
            self.reset()
            self.state = 'pregame'
            self.time()
            return 'all'


# ── Singleton game instance ───────────────────────────────────────────────────

game = Game()


# ── WebSocket broadcast ───────────────────────────────────────────────────────

async def update_view(recipients='all'):
    # Two payloads: one that contains the pictionary word and one that does
    # not. While a drawing is in progress the word goes only to the drawer
    # and to the team that is not guessing (see Game.can_see_word). The host
    # screen is deliberately excluded: it is usually a TV the whole room is
    # looking at, so anything shown there is shown to the guessers. Once the
    # round is revealed, everyone sees it.
    reveal_all = game.state != 'drawing'
    open_data   = json.dumps(game.get_gamestate(show_word=True))
    closed_data = open_data if reveal_all else json.dumps(game.get_gamestate(show_word=False))

    targets = [(ws, open_data if reveal_all else closed_data) for ws in game.viewers]
    if recipients == 'all':
        for ws, player in game.players.items():
            allowed = reveal_all or game.can_see_word(player)
            targets.append((ws, open_data if allowed else closed_data))

    for ws, data in targets:
        try:
            await ws.send_str(data)
        except Exception:
            pass


async def broadcast_stroke(seg, sender):
    """Relay one drawing segment to every screen except the drawer's own."""
    data = json.dumps({'type': 'stroke', 'seg': seg})
    for ws in list(game.viewers) + list(game.players.keys()):
        if ws is sender:
            continue
        try:
            await ws.send_str(data)
        except Exception:
            pass


async def broadcast_canvas():
    """Tell every screen to repaint from scratch (clear / undo)."""
    data = json.dumps({'type': 'canvas', 'strokes': game.strokes})
    for ws in list(game.viewers) + list(game.players.keys()):
        try:
            await ws.send_str(data)
        except Exception:
            pass


# ── Game tick ─────────────────────────────────────────────────────────────────

async def game_tick():
    while True:
        if not game.paused:
            result = game.handle_state(game.state)
            if result:
                await update_view(result)
        await asyncio.sleep(0.05)


# ── WebSocket handler ─────────────────────────────────────────────────────────

async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=120)  # 2 min — phones lock without breaking connection
    await ws.prepare(request)
    game.clients.append(ws)
    print(f'WS connected: {request.remote}')

    try:
        async for msg in ws:
            if msg.type == aiohttp.WSMsgType.TEXT:
                raw = msg.data
                if raw.startswith('Echo') or ':' not in raw:
                    continue
                command, _, parameter = raw.partition(':')
                update = False

                if command == 'loginname':
                    if game.add_player(ws, parameter):
                        while game.stale_sockets:
                            try:
                                await game.stale_sockets.pop().close()
                            except Exception:
                                pass
                        # Push state to the new player directly so they don't
                        # have to wait for the next broadcast event
                        # (a drawer or referee rejoining mid-round gets the word back)
                        await ws.send_str(json.dumps(game.get_gamestate(
                            show_word=game.state != 'drawing'
                            or game.can_see_word(game.players[ws]))))
                        update = 'viewers'

                elif command in HOST_ONLY and ws not in game.hosts:
                    # Host controls need a socket that passed the PIN check.
                    print(f'Ignored host command {command!r} from non-host')

                elif command == 'forcestart':
                    if game.state == 'pregame':
                        game.forcestart = True

                elif command == 'view':
                    # 'view:display' = read-only projector screen, no PIN.
                    # Anything else is a host login, checked against HOST_PIN.
                    if parameter != 'display':
                        if HOST_PIN and parameter != HOST_PIN:
                            await ws.send_str('hostpinbad')
                            continue
                        if ws not in game.hosts:
                            game.hosts.append(ws)
                    if ws not in game.viewers:
                        game.viewers.append(ws)
                    update = 'viewers'

                elif command == 'avatar':
                    if ws in game.players and parameter in AVATARS:
                        game.players[ws].avatar = parameter
                        update = 'all'

                elif command == 'lie':
                    if game.state == 'lietome' and ws in game.players:
                        player = game.players[ws]
                        latinized = unidecode_allcaps_shorten32(parameter)
                        if player.name in game.cur_question.lies:
                            pass  # already submitted
                        elif is_too_close(latinized, game.cur_question.answer):
                            await ws.send_str('liereject:Too close to the real answer — try again!')
                        else:
                            game.cur_question.lies[player.name] = latinized
                            update = 'viewers'

                elif command == 'choice':
                    if game.lie_selection_received(ws, unidecode_allcaps_shorten32(parameter)):
                        update = 'viewers'

                elif command == 'like':
                    if game.like_recieved(ws, unidecode_allcaps_shorten32(parameter)):
                        update = 'viewers'

                elif command == 'pausegame':
                    game.paused = not game.paused
                    if not game.paused:
                        game.time()  # reset timer so remaining time is fair after resume
                    update = 'all'

                elif command == 'endgame':
                    game.reset()
                    game.state = 'pregame'
                    game.paused = False
                    game.time()
                    update = 'all'

                elif command == 'setrounds':
                    if game.state == 'pregame' and ws in game.hosts:
                        try:
                            n = int(parameter)
                            game.questionsperround = max(1, min(n, len(game.questions)))
                            print(f'Questions per round set to {game.questionsperround}')
                            update = 'viewers'
                        except ValueError:
                            pass

                elif command == 'markcorrect':
                    if game.state == 'scoring' and ws in game.hosts and game.cur_question:
                        lie_text = unidecode_allcaps_shorten32(parameter)
                        q = game.cur_question
                        if lie_text not in q.marked_correct:
                            q.marked_correct.add(lie_text)
                            lier_name = next((n for n, l in q.lies.items() if l == lie_text), None)
                            lier = game.get_player_by_name(lier_name) if lier_name else None
                            for chooser_name, choice in q.choices.items():
                                if choice == lie_text:
                                    chooser = game.get_player_by_name(chooser_name)
                                    if chooser:
                                        chooser.correct += 1
                                        print(f'markcorrect: +1 correct to {chooser_name}')
                                    if lier and chooser_name != lier_name:
                                        lier.fooled = max(0, lier.fooled - 1)
                            # lier gets no credit — they submitted it as a lie, not a guess
                            update = 'all'

                elif command == 'setmode':
                    if game.state == 'pregame' and ws in game.hosts:
                        if parameter in ('trivia', 'draw'):
                            game.mode = parameter
                            if parameter == 'draw' and not game.draw_words:
                                game.load_draw_words()
                            print('Mode set to ' + parameter)
                            update = 'all'

                elif command == 'setteams':
                    if game.state == 'pregame' and ws in game.hosts:
                        if parameter == 'on':
                            game.teams_enabled = True
                            if not game.teams_playable():
                                game.autosplit_teams()
                            update = 'all'
                        elif parameter == 'off':
                            game.teams_enabled = False
                            game.clear_teams()
                            update = 'all'
                        elif parameter == 'shuffle':
                            game.autosplit_teams()
                            update = 'all'

                elif command == 'jointeam':
                    try:
                        if game.set_team(ws, int(parameter)):
                            update = 'all'
                    except ValueError:
                        pass

                elif command == 'setdrawtime':
                    if game.state == 'pregame' and ws in game.hosts:
                        try:
                            game.drawtime = max(15, min(300, int(parameter)))
                            print(f'Draw time set to {game.drawtime}s')
                            update = 'all'
                        except ValueError:
                            pass

                elif command == 'setrevealtime':
                    if game.state == 'pregame' and ws in game.hosts:
                        try:
                            game.drawrevealtime = max(3, min(60, int(parameter)))
                            print(f'Reveal time set to {game.drawrevealtime}s')
                            update = 'all'
                        except ValueError:
                            pass

                elif command == 'setdifficulty':
                    if game.state == 'pregame' and ws in game.hosts:
                        if parameter in DRAW_WORDS:
                            game.draw_difficulty = parameter
                            game.load_draw_words()
                            update = 'all'

                elif command == 'stroke':
                    if game.add_stroke(ws, parameter):
                        await broadcast_stroke(game.strokes[-1], ws)

                elif command == 'clearcanvas':
                    if game.clear_strokes(ws):
                        await broadcast_canvas()

                elif command == 'undostroke':
                    if game.undo_stroke(ws):
                        await broadcast_canvas()

                elif command == 'award':
                    # Only someone who can see the word can judge a shout:
                    # the drawer, or a member of the idle team acting as
                    # referee. The host screen may still end a round with
                    # nobody scoring.
                    knows_word = (ws in game.players
                                  and game.can_see_word(game.players[ws]))
                    is_host = ws in game.hosts
                    allowed = knows_word or (is_host and parameter == 'NONE')
                    if allowed and game.award_draw(parameter):
                        update = 'all'

                elif command == 'advancestate':
                    if game.state == 'pregame':
                        game.forcestart = True
                    elif game.state == 'lietome':
                        game.time()
                        game.state = 'lieselection'
                        update = 'all'
                    elif game.state == 'lieselection':
                        game.state = 'scoring'
                        game.do_scoring()
                        game.time()
                        update = 'all'
                    elif game.state == 'scoring':
                        if game.roundcount >= game.questionsperround:
                            game.state = 'finalscoring'
                        else:
                            game.forcestart = True
                            game.state = 'pregame'
                        game.time()
                        update = 'all'
                    elif game.state == 'drawing':
                        # Skipping a drawing round scores it for nobody.
                        game.award_draw('NONE')
                        update = 'all'
                    elif game.state == 'drawreveal':
                        if game.roundcount >= game.questionsperround:
                            game.state = 'finalscoring'
                        else:
                            game.forcestart = True
                            game.state = 'pregame'
                        game.time()
                        update = 'all'
                    elif game.state == 'finalscoring':
                        game.reset()
                        game.state = 'pregame'
                        game.time()
                        update = 'all'

                if update:
                    await update_view(update)

            elif msg.type in (aiohttp.WSMsgType.ERROR, aiohttp.WSMsgType.CLOSE):
                break

    finally:
        print(f'WS disconnected: {request.remote}')
        game.remove_player(ws)

    return ws


# ── URL detection ─────────────────────────────────────────────────────────────

def get_public_urls():
    """Return (http_base_url, ws_url) for QR code and websocket_ip.js."""
    port = int(os.environ.get('PORT', 8000))

    # Render.com sets RENDER_EXTERNAL_URL (https://...)
    render_url = os.environ.get('RENDER_EXTERNAL_URL', '').rstrip('/')
    if render_url:
        ws = render_url.replace('https://', 'wss://').replace('http://', 'ws://') + '/ws'
        return render_url, ws

    # Railway sets RAILWAY_PUBLIC_DOMAIN (no protocol)
    railway = os.environ.get('RAILWAY_PUBLIC_DOMAIN', '')
    if railway:
        http = f'https://{railway}'
        ws   = f'wss://{railway}/ws'
        return http, ws

    # Generic PUBLIC_URL override
    pub = os.environ.get('PUBLIC_URL', '').rstrip('/')
    if pub:
        ws = pub.replace('https://', 'wss://').replace('http://', 'ws://') + '/ws'
        return pub, ws

    # Local — detect LAN IP
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        ip = '127.0.0.1'
    return f'http://{ip}:{port}', f'ws://{ip}:{port}/ws'


# ── HTTP routes ───────────────────────────────────────────────────────────────

async def serve_ws_ip(request):
    """Serve auto-generated websocket_ip.js pointing at the correct WS URL."""
    _, ws_url = get_public_urls()
    js = (f'// Auto-generated by triviuhh.py\n'
          f'function get_websocket_ip() {{ return "{ws_url}"; }}\n')
    return web.Response(text=js, content_type='application/javascript',
                        headers={'Cache-Control': 'no-cache'})


PUBLIC_EXTS = {'.html', '.js', '.css', '.png', '.jpg', '.jpeg', '.gif', '.svg',
               '.ico', '.webp', '.avif', '.woff', '.woff2', '.ttf', '.mp3', '.wav'}


async def static_handler(request):
    """Serve static files from the working directory."""
    path = request.match_info.get('path', 'index.html') or 'index.html'
    # Only web assets, never dotfiles/dirs (.git) or anything else in the
    # folder (server code, question files, run-public.ps1 with the PIN).
    parts = path.replace('\\', '/').split('/')
    if any(p.startswith('.') for p in parts) or \
            os.path.splitext(path)[1].lower() not in PUBLIC_EXTS:
        raise web.HTTPNotFound()
    # Prevent directory traversal
    root = os.getcwd()
    target = os.path.normpath(os.path.join(root, path))
    if not target.startswith(root + os.sep):
        raise web.HTTPForbidden()
    if not os.path.isfile(target):
        raise web.HTTPNotFound()
    resp = web.FileResponse(target)
    if target.endswith(('.html', '.js', '.css')):
        # Browsers (Fire TV Silk especially) kept stale pages after updates.
        resp.headers['Cache-Control'] = 'no-cache'
    return resp


# ── Entry point ───────────────────────────────────────────────────────────────

async def main():
    port      = int(os.environ.get('PORT', 8000))
    http_url, _ = get_public_urls()

    # Generate QR code for the join URL
    try:
        qr = pyqrcode.create(http_url)
        qr.png('qrcode.png', scale=6)
        print(f'QR code -> {http_url}')
    except Exception as e:
        print(f'QR code error: {e}')

    # Load questions
    qfile = os.environ.get('QUESTIONS_FILE', 'questions2.csv')
    if os.path.exists(qfile):
        game.load_questions(qfile)
    else:
        print(f'Warning: {qfile} not found — no questions loaded')

    # Build aiohttp app
    @web.middleware
    async def frame_options_middleware(request, handler):
        response = await handler(request)
        # Allow any site to embed us in an iframe (needed for Google Sites)
        response.headers['X-Frame-Options'] = 'ALLOWALL'
        response.headers['Content-Security-Policy'] = "frame-ancestors *;"
        return response

    app = web.Application(middlewares=[frame_options_middleware])
    app.router.add_get('/ws',               ws_handler)
    app.router.add_get('/websocket_ip.js',  serve_ws_ip)
    # Read-only big screen for a projector (host.html in display mode).
    app.router.add_get('/display',          lambda r: web.FileResponse(
        'host.html', headers={'Cache-Control': 'no-cache'}))
    app.router.add_get('/',                 lambda r: web.FileResponse(
        'index.html', headers={'Cache-Control': 'no-cache'}))
    app.router.add_get('/{path:.+}',        static_handler)

    # Start game tick
    asyncio.create_task(game_tick())

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    print(f'Triviuhh running -> {http_url}')
    await asyncio.Future()  # run forever


if __name__ == '__main__':
    asyncio.run(main())
