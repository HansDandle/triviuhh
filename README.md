# Triviuhh

A multiplayer party trivia-bluffing game playable over LAN or the internet. Players are given a trivia question and must write a convincing fake answer — then try to guess the real one from all the lies. Points are awarded for guessing correctly and for fooling other players.

Inspired by / based on the original work by [@Beherith](https://github.com/Beherith/fakeage) — thank you for the foundation!

---

## Live demo

**[https://triviuhh.onrender.com](https://triviuhh.onrender.com)**  
*(free tier — may take ~30s to wake up)*

---

## Game modes

Pick the mode in the lobby on the host screen. Both modes can be played solo or in two teams.

| Mode | What happens |
|---|---|
| 🤥 **Trivia** | The original bluffing game — write a fake answer, then spot the real one. |
| 🎨 **Pictionary** | One player draws on their phone, the drawing appears live on the TV, everyone else shouts guesses. |

### Teams

Toggle **Teams** in the lobby and players are dealt onto **Red** and **Blue**. Players can
tap either colour on their phone to switch sides, and the host can **🔀 Reshuffle**. Both
sides need at least one player before the game will start.

Team totals appear in the host sidebar. A team's score is every member's own points plus
any points awarded straight to the team in pictionary. Team membership survives *End Game*,
so a group can play several rounds without picking sides again.

---

## How to play

### Trivia — players (phones)
1. Visit the game URL or scan the QR code shown on the host screen.
2. Enter your name and tap **Play!**
3. Each round:
   - **Lie phase** — read the question and type a convincing fake answer.
   - **Vote phase** — all answers (real + lies) are shown. Pick the one you think is true.
   - **Reveal phase** — see who wrote which lie, who was fooled, and who guessed right.
4. After all rounds, final scores are shown.

### Pictionary — players (phones)
1. Join exactly as above.
2. Each round the server picks a drawer. With teams on, the turn alternates between
   Red and Blue, and nobody draws twice until everyone has had a turn.
3. **If it's your turn**, your phone shows the word plus a canvas. Draw with your finger.
   You get seven colours (the last one is an eraser), three brush sizes, **↩ Undo** and **🗑 Clear**.
4. **If it isn't**, your phone mirrors the drawing as it appears and tells you to shout
   your guesses out loud. The word is never sent to your phone, so there is nothing to peek at.
5. The host awards the point, and the word is revealed to everyone.

### Host (TV / projector)
1. Open `host.html` and enter the host PIN.
2. Choose the **game**, whether to use **teams**, and how many rounds. Pictionary also has
   an **Easy / Medium / Hard** word difficulty.
3. Set the **draw time** and **reveal** length if the defaults don't suit the room.
4. Wait for players to join, then press **▶ START GAME**.
5. Use **⏭ Skip** to advance a phase early, **⏸ Pause** to freeze the timer mid-round, and
   **⏹ End Game** to reset to the lobby.
6. **In trivia**, during the reveal use **✔ Accept as correct** on any lie card to
   retroactively award points if a player's answer was technically right.
7. **In pictionary**, the host screen shows the drawing and who is drawing, and
   deliberately **never shows the word** — it is usually a TV the whole room is
   watching, so anything on it is visible to the guessers. Scoring happens on the
   phones of the people who can legitimately see the word. Use **⏭ Skip** if a round
   needs ending from the TV.

---

## Scoring

### Trivia

| Event | Points |
|---|---|
| Guessing the correct answer | +1 |
| Another player picks your lie | +1 per player fooled |
| Host marks your lie as correct | +1 (retroactive) |

All answers are normalised to uppercase ASCII. The server fuzzy-matches submitted lies against the real answer (substring, word overlap, and character similarity) to prevent players submitting the answer as their lie.

### Pictionary

| Event | Points |
|---|---|
| The guessing team gets it (teams on) | +1 to that team |
| Someone gets it (solo) | +1 to the guesser **and** +1 to the drawer |
| Timer runs out, or the round is given up | no points |

With teams on there is no choice of *which* team to award, because only the drawer's
own side is guessing. Only people who can see the word may score a round — the drawer
and the idle team. A guesser sending an award command is ignored, and so is the TV
(beyond ending a round with no score).

Scores survive a phone dropping out mid-game, so anyone can rejoin under the same name
and pick up where they left off. **End Game** clears them for the next game.

### Timings

| Phase | Default | Host adjustable |
|---|---|---|
| Write a lie | 60s | — |
| Vote | 30s | — |
| Trivia reveal | 20s | — |
| Drawing | 60s | ✅ 15–300s, in 15s steps |
| Drawing reveal | 15s | ✅ 5–60s, in 5s steps |

The two drawing timers have **− / +** controls in the lobby next to the round count,
shown only in pictionary mode. 60s is a brisk round; bump it up for a harder word list.
The drawing timer is only a backstop anyway — the round ends the moment you award the point.

---

## Running locally

```bash
pip install -r requirements.txt
python triviuhh.py
```

Then open `http://localhost:8000` on player phones and `http://localhost:8000/host.html` on the host screen.

The server auto-detects your LAN IP and generates a QR code (`qrcode.png`) pointing to it.

---

## Deployment (Render.com / Railway)

`triviuhh.py` is a single-port [aiohttp](https://docs.aiohttp.org/) server that serves static files over HTTP and handles the game over WebSocket at `/ws`. It auto-detects `RENDER_EXTERNAL_URL`, `RAILWAY_PUBLIC_DOMAIN`, or `PUBLIC_URL` environment variables to generate the correct WebSocket URL for clients.

A `render.yaml` and `Procfile` are included for one-click deploy.

---

## Drawing words

Pictionary words live in the `DRAW_WORDS` dict at the top of `triviuhh.py`, split into
`easy`, `medium` and `hard`. Add your own by editing those lists — inside jokes land much
better than the stock words. The host picks the tier from the lobby.

---

## Questions format

The server loads `questions2.csv` by default (set `QUESTIONS_FILE` env var to override).

**CSV** — must have a header row with at least `Question` and `Answer` columns.  
Optional: `Category` and `Sub_Category` are displayed on the host dashboard as context clues.

```csv
Question,Answer,Category,Sub_Category
What is the speed of light?,299792458 M/S,Science,Physics
```

**TSV** — tab-separated, one question per line:
```
Question\tAnswer\tCategory (optional)\tFlavour (optional)
```

---

## Project structure

| File | Purpose |
|---|---|
| `triviuhh.py` | Production server — aiohttp, HTTP + WebSocket on one port |
| `fakeage_server_ws3.py` | Legacy async server (websockets library) |
| `fakeage_server.py` | Legacy server (SimpleWebSocketServer) |
| `index.html` | Player phone UI (jQuery Mobile, dark theme) — includes the drawing canvas |
| `host.html` | Host/TV dashboard (vanilla JS, dark mode) — includes the big drawing view |
| `questions2.csv` | 30 000+ trivia questions |

---

## Credits

Original game concept and server by **Peter Sárközy (Beherith)**:  
[https://github.com/Beherith/fakeage](https://github.com/Beherith/fakeage)

Triviuhh is a heavily extended fork — rebranded UI, dark theme, online deployment, timer-authoritative game flow, host controls, fuzzy answer matching, auto-reconnect, two-team play, and a live-drawing pictionary mode.
