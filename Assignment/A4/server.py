"""
To run this game:
1. Start the server in one terminal: python server.py
2. Start two clients in separate terminals: python client.py
3. Follow the prompts to place ships and attack.
"""

import logging

from flask import Flask, jsonify, request

host = "127.0.0.1"
port = 5000
columns = "ABCDEFG"
rows = "1234567"
max_tries = 3  # Attacks allowed per turn

app = Flask(__name__)

# Game state.
joined = {1: False, 2: False}
ships = {1: None, 2: None}
attacks = {1: {}, 2: {}}  # Attacks made by each player

state = {
    "turn": 1,
    "tries_left": max_tries,
    "winner": None,
    "last_attack": None,
}


def error(message, code):
    return jsonify({"error": message}), code


def other(player):
    return 2 if player == 1 else 1


def clean_position(text):
    """Return a normalized position such as 'D4', or None if invalid."""
    if not isinstance(text, str):
        return None

    text = text.strip().upper()
    if len(text) != 2:
        return None
    if text[0] not in columns or text[1] not in rows:
        return None

    return text


def check_player(player):
    """Return an error response if the player is invalid or has not joined."""
    if player not in (1, 2):
        return error("Player must be 1 or 2.", 400)
    if not joined[player]:
        return error("That player has not joined the game.", 403)
    return None


def get_phase():
    if state["winner"] is not None:
        return "finished"
    if ships[1] is not None and ships[2] is not None:
        return "playing"
    return "setup"


def make_grid():
    return [["?"] * 7 for _ in range(7)]


def put_on_grid(grid, position, symbol):
    column = columns.index(position[0])
    row = int(position[1]) - 1
    grid[row][column] = symbol


def build_boards(player):
    opponent = other(player)
    your_grid = make_grid()
    opponent_grid = make_grid()

    if ships[player] is not None:
        put_on_grid(your_grid, ships[player], "S")

    for position, symbol in attacks[opponent].items():
        put_on_grid(your_grid, position, symbol)

    for position, symbol in attacks[player].items():
        put_on_grid(opponent_grid, position, symbol)

    if get_phase() == "finished" and ships[opponent] not in attacks[player]:
        put_on_grid(opponent_grid, ships[opponent], "S")

    return your_grid, opponent_grid


@app.route("/status", methods=["GET"])
def status():
    phase = get_phase()
    current_turn = state["turn"] if phase == "playing" else None

    return jsonify({
        "phase": phase,
        "current_turn": current_turn,
        "winner": state["winner"],
        "last_attack": state["last_attack"],
    })


@app.route("/tries/<int:player>", methods=["GET"])
def tries(player):
    problem = check_player(player)
    if problem is not None:
        return problem

    is_your_turn = get_phase() == "playing" and state["turn"] == player
    tries_remaining = state["tries_left"] if is_your_turn else 0

    return jsonify({
        "is_your_turn": is_your_turn,
        "tries_remaining": tries_remaining,
        "max_tries": max_tries,
    })


@app.route("/board/<int:player>", methods=["GET"])
def board(player):
    problem = check_player(player)
    if problem is not None:
        return problem

    your_grid, opponent_grid = build_boards(player)
    return jsonify({
        "your_grid": your_grid,
        "opponent_grid": opponent_grid,
    })


@app.route("/join", methods=["POST"])
def join():
    for player in (1, 2):
        if not joined[player]:
            joined[player] = True
            print(f"Player {player} joined.")
            return jsonify({"player": player})

    return error("The game is full (two players have already joined).", 409)


@app.route("/place", methods=["POST"])
def place():
    data = request.get_json(silent=True) or {}
    player = data.get("player")

    problem = check_player(player)
    if problem is not None:
        return problem

    if ships[player] is not None:
        return error("You already placed your ship.", 409)

    position = clean_position(data.get("position"))
    if position is None:
        return error(
            "Invalid position. Use a letter A-G and a number 1-7, e.g. D4.",
            400,
        )

    ships[player] = position
    print(f"Player {player} placed their ship.")

    if get_phase() == "playing":
        print("Both ships are placed. Player 1 goes first.")

    return jsonify({"message": f"Ship placed at {position}."})


@app.route("/attack", methods=["POST"])
def attack():
    data = request.get_json(silent=True) or {}
    player = data.get("player")

    problem = check_player(player)
    if problem is not None:
        return problem

    phase = get_phase()
    if phase == "finished":
        return error("The game is over.", 409)
    if phase != "playing":
        return error("Both players must place their ships before attacking.", 409)
    if state["turn"] != player:
        return error(
            f"It is not your turn. Waiting for Player {state['turn']}.",
            403,
        )

    position = clean_position(data.get("position"))
    if position is None:
        return error(
            "Invalid position. Use a letter A-G and a number 1-7, e.g. D4.",
            400,
        )
    if position in attacks[player]:
        return error(
            f"You already attacked {position}. Choose a new position.",
            409,
        )

    opponent = other(player)
    turn_ended = False

    if position == ships[opponent]:
        result = "HIT"
        attacks[player][position] = "H"
        state["winner"] = player
    else:
        result = "MISS"
        attacks[player][position] = "X"
        state["tries_left"] -= 1

        if state["tries_left"] == 0:
            state["turn"] = opponent
            state["tries_left"] = max_tries
            turn_ended = True

    state["last_attack"] = {
        "player": player,
        "position": position,
        "result": result,
    }

    print(f"Player {player} attacked {position} - {result}")
    if result == "HIT":
        print(f"Player {player} wins!")

    tries_remaining = state["tries_left"]
    if turn_ended or result == "HIT":
        tries_remaining = 0

    return jsonify({
        "result": result,
        "position": position,
        "tries_remaining": tries_remaining,
        "turn_ended": turn_ended,
        "game_over": state["winner"] is not None,
    })


if __name__ == "__main__":
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    print(f"Battleship server running on http://{host}:{port}")
    print("Waiting for two players to join. Press Ctrl+C to stop.")

    # Single-threaded handling keeps this simple in-memory game state safe.
    app.run(host=host, port=port, debug=False, threaded=False)
