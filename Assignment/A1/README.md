# Andrew Huff 
# Andrew's Football Game

A 2D American football simulation that runs in a web browser and can be played against the CPU or against another person over a network.

- **Course:** 5383 Advanced OOP, MSU Texas
- **Author:** Andrew Huff
- **Built with:** Python, Pygame (compiled to run in the browser by Pygbag), WebSockets and asyncio

The game began as a console program (`driver.py`) and was extended into a networked browser game. The original game logic was kept and now runs on a server. The browser only draws the game and sends the player's choices.

## Features

- Human vs CPU and Human vs Human modes, chosen on a start menu
- Run or Pass play calls (buttons, or the `R` and `P` keys)
- A full game of 4 quarters with 6 plays each (24 plays), then a game-over screen with the final score and winner
- A "TOUCHDOWN!" pop-up whenever either team scores
- A scoreboard with the score, quarter, down and distance, and a short result for the last play (for example "Sacked -6 yds" or "Run +12 yds - First down!")
- Player sprites (QB, RB, WR, DL, LB, CB) that line up in formation and slide to their new spots after each play
- A field with end zones labeled HOME and AWAY, yard lines, hash marks and a midfield logo
- Connection messages, including a notice if the connection to the server is lost or an opponent leaves

## Project structure

```
project/
  players.py          Player classes (QuarterBack, RunningBack, WideReceiver,
                      Deflineman, LineBacker, CornerBack)
  team_info.py        Team: name, rosters, score
  game_info.py        GameState: downs, field position, play resolution, scoring
  driver.py           Original console version of the game
  server.py           WebSocket server (port 8765)
  test_client.py      Early test script for the server (see Notes)
  pygamestuff/
    main.py           Browser client (Pygame, built with Pygbag)
```

### What each file does

| File | Responsibility |
|---|---|
| `players.py` | `Player` base class and one subclass per position. Each has its own attributes and methods (`throw`, `run`, `catch`, `sack`, `tackle`) that use random rolls to decide outcomes. |
| `team_info.py` | `Team` holds the name, offensive and defensive players, and the score. It has a getter for each position and `update_score()`. |
| `game_info.py` | `GameState` coordinates a game: possession, down, yards to go, field position, running and passing, first downs, turnovers on downs and touchdowns. |
| `driver.py` | Plays the game in the console, 4 quarters of 6 plays. |
| `server.py` | Runs the games over WebSockets. It enforces turns and game length, plays the CPU's turns and sends game state to the clients. |
| `pygamestuff/main.py` | The browser client. It draws the field, sprites, scoreboard and pop-ups, and sends the player's choices to the server. |

## Requirements

- Python 3.10 or newer
- The `websockets` and `pygbag` packages

```
pip install websockets pygbag
```

## How to run

You need two terminals, both in the project folder.

**Terminal 1: the game server**

```
python server.py
```

It prints `WebSocket server listening on port 8765`. Leave it running.

**Terminal 2: the browser client**

```
python -m pygbag pygamestuff
```

Wait for the build to finish, then open `http://localhost:8000` in your browser and click the page when it says it is ready.

If the page looks out of date after you change `main.py`, delete the `pygamestuff/build` folder, build again, and reload in an Incognito window.

## How to play

1. Choose **Human vs CPU** (press `1`) or **Human vs Human** (press `2`).
2. When your team has the ball, choose **Run** (`R`) or **Pass** (`P`).
3. The CPU, or your opponent, plays when the ball is theirs. The gold outline on the scoreboard shows who has the ball.
4. After play 24 the game ends. Refresh the page to play again.

**Human vs Human:** the first player to choose it waits as the Home team (blue). Open the page in a second browser tab or window, choose Human vs Human, and you join as the Away team (red). Use an Incognito window for the second player if the two tabs interfere with each other.

## How it works

### Architecture

```
Browser (Pygame client)  <--- WebSocket / JSON --->  Server (asyncio)  --->  GameState, Team, Player classes
   draws the game                                      runs the game
   sends play calls                                    holds all game state
```

The server is authoritative. Only the server holds the game state. Clients send what they want to do and draw the state they receive, so a client cannot change the score or break the rules.

### Messages

Client to server:

| Message | Meaning |
|---|---|
| `{"type": "join", "mode": "cpu" or "pvp"}` | Start a game in the chosen mode |
| `{"type": "play_call", "value": "run" or "pass"}` | Call a play |
| `{"type": "get_state"}` | Ask for the current state |

Server to client:

| Message | Meaning |
|---|---|
| `assigned` | Which team (`home` or `away`) this player controls, and the mode |
| `state` | The full game state: score, quarter, down, yards to go, field position, possession, play count, game over and winner, an optional touchdown `event`, and a short last-play `result` |
| `error` | A rejected request, such as "not your turn" or "the game is over" |
| `opponent_left` | The other player disconnected |

### Key design decisions

- **Logic separate from the interface.** The same player, team and game classes run in the console version and behind the server.
- **Extending, not editing.** `TrackedGameState` subclasses `GameState` to record a description of each play. `Match` wraps one game and its players.
- **asyncio without threads.** Each connection has its own coroutine. A play contains no `await`, so it cannot be interrupted halfway. Turns are enforced by checking which team has the ball.
- **Server-side rules.** The server counts plays, works out the quarter, ends the game after 24 plays and detects touchdowns by comparing the score before and after a play.
- **Every message is kept by the client.** The browser side logs all messages instead of only the newest, so a touchdown is never lost when the CPU plays quickly.
- **Sprites mirror the player classes.** `PlayerSprite` is a base class with one subclass per position, and `FieldAnimation` moves them to new formations.

## Notes and known limitations

- **Touchdown fix in `game_info.py`.** In the touchdown branch of `_process_result`, call `change_possession()` first and `reset_drive()` second, so the team receiving the ball starts on its own 25-yard line.
- **`test_client.py`** was written before the start menu was added. The server now needs a `join` message before a play call, so the script needs one added to work again.
- Sprites slide to the new formation after a play but do not act out the play itself.
- There is no automatic reconnect. If the connection drops, refresh the page.
- Human vs Human pairs the first two players who choose it. There are no room codes.
- One server process keeps all games in memory.
- The server and Pygbag's local web server must both be running on the same computer, using ports 8765 and 8000.
