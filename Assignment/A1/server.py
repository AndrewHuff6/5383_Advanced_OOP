# Week 5 - WebSocket server that runs the game
# The client first sends {"type": "join", "mode": "cpu" or "pvp"}.
#   cpu: the player gets their own game against the CPU.
#   pvp: the first player waits in a lobby, the second player joins them as the away team.
# After that, the client sends play calls (run or pass). The server runs each one with
# GameState.run_play() and sends the new game state to the player(s) in that match.
# players.py, team_info.py and game_info.py are imported exactly as they are.

import asyncio
import json
import websockets

from players import QuarterBack, RunningBack, WideReceiver, Deflineman, LineBacker, CornerBack
from team_info import Team
from game_info import GameState

PORT = 8765
CPU_PLAY_DELAY = 0.5     # seconds between the CPU's plays, so you can watch the ball move
TOUCHDOWN_PAUSE = 2.5    # seconds to wait after a touchdown so the pop-up can finish

# the same game length as driver.py: 4 quarters of 6 plays (every play counts, run by either team)
QUARTERS = 4
PLAYS_PER_QUARTER = 6
TOTAL_PLAYS = QUARTERS * PLAYS_PER_QUARTER


# GameState with one extra feature: it remembers a short description of the last play.
# game_info.py itself is not changed; this subclass only adds to it.
class TrackedGameState(GameState):
    last_result = ""   # e.g. "Home Team: Run +7 yds - First down!"

    def run_play(self, play_call=None):
        self._call = play_call          # None means the CPU's random choice, worked out below
        self._team = self.possession
        super().run_play(play_call)

    def _resolve_run(self, rb, dl, lb):
        self._kind = "run"
        return super()._resolve_run(rb, dl, lb)

    def _resolve_pass(self, qb, wr, dl, cb):
        self._kind = "pass"
        return super()._resolve_pass(qb, wr, dl, cb)

    def _process_result(self, yards):
        team = self._team
        score_before = team.score
        super()._process_result(yards)

        # the plain words for the play itself
        if self._kind == "pass" and yards < 0:
            text = f"Sacked {yards} yds"
        elif self._kind == "pass" and yards == 0:
            text = "Incomplete pass"
        elif self._kind == "run" and yards == 0:
            text = "Run: no gain"
        else:
            label = "Run" if self._kind == "run" else "Pass"
            text = f"{label} {yards:+d} yds"

        # what the play led to
        if team.score > score_before:
            text += " - TOUCHDOWN!"
        elif self.possession is not team:
            text += " - Turnover on downs"
        elif self.down == 1 and yards > 0:
            text += " - First down!"

        self.last_result = f"{team.name}: {text}"


# builds the same two teams that driver.py builds
def build_game():
    # Team one (home), blue, drives left to right
    home_team = Team("Home Team",
                     [QuarterBack("Andrew"), RunningBack("John"), WideReceiver("Mike")],
                     [Deflineman("James"), LineBacker("David"), CornerBack("Chris")])

    # Team two (away), red, drives right to left. The CPU in cpu mode, a second player in pvp mode
    away_team = Team("Away Team",
                     [QuarterBack("Tom"), RunningBack("Jerry"), WideReceiver("Sam")],
                     [Deflineman("Bob"), LineBacker("Steve"), CornerBack("Alex")])

    return home_team, away_team, TrackedGameState(home_team, away_team)


# One game and the people in it. Every match has its own teams and score,
# so one player's game never affects another's.
class Match:
    def __init__(self, mode):
        self.mode = mode                          # "cpu" or "pvp"
        self.home_team, self.away_team, self.game = build_game()
        self.players = {"home": None, "away": None}   # the websocket of each role
        self.plays_played = 0
        self.opponent_left = False                # True if a pvp player disconnected mid-game

    def started(self):
        # a cpu match starts right away, a pvp match needs both players
        return self.mode == "cpu" or (self.players["home"] and self.players["away"])

    def game_over(self):
        return self.plays_played >= TOTAL_PLAYS

    def winner(self):
        if not self.game_over():
            return None
        if self.home_team.score > self.away_team.score:
            return "home"
        if self.away_team.score > self.home_team.score:
            return "away"
        return "tie"

    def role_with_ball(self):
        return "home" if self.game.possession is self.home_team else "away"

    # packs the current game state into a dictionary that can be sent as JSON.
    # event describes something that just happened (a touchdown), or None
    def snapshot(self, event=None):
        game = self.game
        return {
            "type": "state",
            "down": game.down,
            "yards_to_go": game.yards_to_go,
            "field_position": game.field_position,  # yards from the possessing team's own end zone
            "possession": self.role_with_ball(),
            "quarter": game.quarter,
            "score": {"home": self.home_team.score, "away": self.away_team.score},
            "teams": {"home": self.home_team.name, "away": self.away_team.name},
            "plays_played": self.plays_played,
            "total_plays": TOTAL_PLAYS,
            "game_over": self.game_over(),
            "winner": self.winner(),
            "event": event,
            "result": game.last_result,  # short text describing the last play
        }

    # runs one play with the existing game logic and counts it.
    # no play_call means the game picks run or pass at random (used for the CPU).
    # returns a touchdown event if a team scored on that play, otherwise None
    def play(self, play_call=None):
        score_before = (self.home_team.score, self.away_team.score)
        self.game.run_play(play_call)
        self.plays_played += 1

        # the quarter changes every 6 plays and stays at 4 when the game ends
        self.game.quarter = min(QUARTERS, self.plays_played // PLAYS_PER_QUARTER + 1)

        # a changed score means a touchdown was scored on this play
        if self.home_team.score > score_before[0]:
            return {"type": "touchdown", "team": "home", "team_name": self.home_team.name}
        if self.away_team.score > score_before[1]:
            return {"type": "touchdown", "team": "away", "team_name": self.away_team.name}
        return None

    # sends one message to every player in this match
    async def send_all(self, message):
        text = json.dumps(message)
        for websocket in self.players.values():
            if websocket is not None:
                try:
                    await websocket.send(text)
                except websockets.ConnectionClosed:
                    pass   # that player's own handler cleans up

    async def broadcast_state(self, event=None):
        await self.send_all(self.snapshot(event))

    # in cpu mode the CPU keeps playing until the ball comes back to the player or the game ends
    async def run_cpu_turns(self):
        while self.role_with_ball() == "away" and not self.game_over():
            await asyncio.sleep(CPU_PLAY_DELAY)  # pause here without blocking anything else
            event = self.play()
            await self.broadcast_state(event)
            # let the touchdown pop-up finish before the next play
            if event and not self.game_over():
                await asyncio.sleep(TOUCHDOWN_PAUSE)


waiting_match = None   # the pvp match that has one player and is waiting for a second


async def send_to(websocket, message):
    await websocket.send(json.dumps(message))


async def send_error(websocket, text):
    await send_to(websocket, {"type": "error", "value": text})


# handles {"type": "join", "mode": "cpu" or "pvp"}. returns (match, role) for this player
async def join(websocket, mode):
    global waiting_match

    if mode == "cpu":
        match = Match("cpu")
        match.players["home"] = websocket
        await send_to(websocket, {"type": "assigned", "role": "home", "mode": "cpu", "started": True})
        await match.broadcast_state()
        return match, "home"

    # pvp: join the waiting match as the away team, or start a new one as the home team
    if waiting_match is not None:
        match, waiting_match = waiting_match, None
        match.players["away"] = websocket
        await send_to(websocket, {"type": "assigned", "role": "away", "mode": "pvp", "started": True})
        await match.broadcast_state()   # both players get the first state, the game begins
        return match, "away"

    match = Match("pvp")
    match.players["home"] = websocket
    waiting_match = match
    await send_to(websocket, {"type": "assigned", "role": "home", "mode": "pvp", "started": False})
    return match, "home"


# runs when a player disconnects
async def leave(match, role):
    global waiting_match
    if match is None:
        return
    if match is waiting_match:
        waiting_match = None   # nobody is left in the lobby
    match.players[role] = None

    # in pvp the other player is told, unless the game had already finished
    if match.mode == "pvp" and not match.game_over():
        match.opponent_left = True
        await match.send_all({"type": "opponent_left"})


# handles a {"type": "play_call", "value": "run" or "pass"} message
async def handle_play_call(match, role, websocket, data):
    play_call = data.get("value")

    if match.opponent_left:
        await send_error(websocket, "your opponent left")
        return
    if not match.started():
        await send_error(websocket, "waiting for an opponent")
        return
    if match.game_over():
        await send_error(websocket, "the game is over")
        return
    if play_call not in ("run", "pass"):
        await send_error(websocket, "play call must be run or pass")
        return

    # turn check: only the team with the ball may call a play
    if match.role_with_ball() != role:
        await send_error(websocket, "not your turn")
        return

    event = match.play(play_call)
    await match.broadcast_state(event)

    if match.mode == "cpu":
        # after a touchdown, give the pop-up time to finish before the CPU starts
        if event and not match.game_over():
            await asyncio.sleep(TOUCHDOWN_PAUSE)
        await match.run_cpu_turns()


# Runs once per connected client (one coroutine per connection)
async def handler(websocket):
    print("Client connected")
    match, role = None, None
    try:
        async for message in websocket:
            print(f"Received: {message}")
            try:
                data = json.loads(message)
            except ValueError:
                continue
            kind = data.get("type")

            if kind == "join":
                if match is None and data.get("mode") in ("cpu", "pvp"):
                    match, role = await join(websocket, data["mode"])
            elif match is None:
                await send_error(websocket, "choose a game mode first")
            elif kind == "get_state":
                if match.started():
                    await send_to(websocket, match.snapshot())
            elif kind == "play_call":
                await handle_play_call(match, role, websocket, data)
    except websockets.ConnectionClosed:
        pass
    finally:
        await leave(match, role)
    print("Client disconnected")


async def main():
    # 0.0.0.0 so other devices (or a Codespace's port forwarding) can reach the server
    async with websockets.serve(handler, "0.0.0.0", PORT):
        print(f"WebSocket server listening on port {PORT}")
        await asyncio.Future()  # run forever


asyncio.run(main())