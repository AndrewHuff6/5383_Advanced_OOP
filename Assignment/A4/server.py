"""
   To run this game, follow these steps:
    1. Start the server in one terminal:
     python server.py
    2. Start two clients in separate terminals:
     python client.py
    3. The clients will ask for your input to place ships and attack. Follow the prompts.
"""

import logging # reccomonded by claude to hide the one-line-per-request messages (the clients ask for updates often)

from flask import Flask, jsonify, request

host = "127.0.0.1"
port = 5000
columns = "ABCDEFG"
rows = "1234567"
max_tries = 3  # attacks allowed per turn


app = Flask(__name__)

# game state 

joined = {1: False, 2: False}   # check if each player has joined 
ships = {1: None, 2: None}      # each player's ship position
attacks = {1: {}, 2: {}}        # attacks made by each playerF

state = {
    "turn": 1,                  # whose turn it is
    "tries_left": max_tries,    # tries left in the current turn
    "winner": None,
    "last_attack": None,
}



# helper functions
def error(message, code):
    return jsonify({"error": message}), code


def other(player):
    if player == 1:
        return 2
    return 1

# Return a position like "D4" (uppercase), or None if it is not valid.
def clean_position(text):
    if not isinstance(text, str):
        return None
    text = text.strip().upper()
    if len(text) != 2:
        return None
    if text[0] not in columns or text[1] not in rows:
        return None
    return text

# Return an error response if the player is invalid, otherwise None.
def check_player(player):
    if player not in (1, 2):
        return error("Player must be 1 or 2.", 400)
    if not joined[player]:
        return error("That player has not joined the game.", 403)
    return None

# get the current phase of the game: "setup", "playing", or "finished"
def get_phase():
    if state["winner"] is not None:
        return "finished"
    if ships[1] is not None and ships[2] is not None:
        return "playing"
    return "setup"

# create the 7x7 grid for the player to see their own ship and the attacks made by both players
def make_grid():
    grid = []
    for row in range(7):
        grid.append(["?"] * 7)
    return grid

# put the ship and attacks on the grid for the player to see
def put_on_grid(grid, position, symbol):
    column = columns.index(position[0])
    row = int(position[1]) - 1
    grid[row][column] = symbol

# return (your_grid, opponent_grid) as seen by one player
def build_boards(player):
    opponent = other(player)
    your_grid = make_grid()
    opponent_grid = make_grid()

    # your grid
    if ships[player] is not None:
        put_on_grid(your_grid, ships[player], "S")
    for position in attacks[opponent]:
        put_on_grid(your_grid, position, attacks[opponent][position])

    # opponent grid
    for position in attacks[player]:
        put_on_grid(opponent_grid, position, attacks[player][position])

    # show where the opponent's ship was
    if get_phase() == "finished":
        if ships[opponent] not in attacks[player]:
            put_on_grid(opponent_grid, ships[opponent], "S")

    return your_grid, opponent_grid


# routes - claude helped with the decorators and partially in some functionality

@app.route("/status", methods=["GET"])
def status():
    phase = get_phase()
    current_turn = None
    if phase == "playing":
        current_turn = state["turn"]
    return jsonify({
        "phase": phase,                  # setup, playing, or finished
        "current_turn": current_turn,
        "winner": state["winner"],
        "last_attack": state["last_attack"],
    })


@app.route("/tries/<int:player>", methods=["GET"])
def tries(player):
    problem = check_player(player)
    if problem is not None:
        return problem

    is_your_turn = (get_phase() == "playing" and state["turn"] == player)
    tries_remaining = 0
    if is_your_turn:
        tries_remaining = state["tries_left"]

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
    return jsonify({"your_grid": your_grid, "opponent_grid": opponent_grid})



@app.route("/join", methods=["POST"])
def join():
    for player in (1, 2):
        if not joined[player]:
            joined[player] = True
            print("Player", player, "joined.")
            return jsonify({"player": player})
    return error("The game is full (two players have already joined).", 409)


@app.route("/place", methods=["POST"])
def place():
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    player = data.get("player")

    problem = check_player(player)
    if problem is not None:
        return problem

    if ships[player] is not None:
        return error("You already placed your ship.", 409)

    position = clean_position(data.get("position"))
    if position is None:
        return error("Invalid position. Use a letter A-G and a number 1-7, e.g. D4.", 400)

    ships[player] = position
    print("Player", player, "placed their ship.")  # the location stays secret
    if get_phase() == "playing":
        print("Both ships are placed. Player 1 goes first.")
    return jsonify({"message": "Ship placed at " + position + "."})


@app.route("/attack", methods=["POST"])
def attack():
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    player = data.get("player")

    # check if a valid request
    problem = check_player(player)
    if problem is not None:
        return problem

    phase = get_phase()
    if phase == "finished":
        return error("The game is over.", 409)
    if phase != "playing":
        return error("Both players must place their ships before attacking.", 409)
    if state["turn"] != player:
        return error("It is not your turn. Waiting for Player " + str(state["turn"]) + ".", 403)

    position = clean_position(data.get("position"))
    if position is None:
        return error("Invalid position. Use a letter A-G and a number 1-7, e.g. D4.", 400)
    if position in attacks[player]:
        # Rejected without using up a try, so the player can choose again
        return error("You already attacked " + position + ". Choose a new position.", 409)

    # then carry out the attack
    opponent = other(player)
    turn_ended = False

    if position == ships[opponent]:
        result = "HIT"
        attacks[player][position] = "H"
        state["winner"] = player  # one ship per player, so one hit wins
    else:
        result = "MISS"
        attacks[player][position] = "X"
        state["tries_left"] = state["tries_left"] - 1
        if state["tries_left"] == 0:
            state["turn"] = opponent
            state["tries_left"] = max_tries
            turn_ended = True

    state["last_attack"] = {"player": player, "position": position, "result": result}
    print("Player", player, "attacked", position, "-", result)
    if result == "HIT":
        print("Player", player, "wins!")

    # inform the client how many tries are left (or 0 if the turn ended or the game is over)
    tries_remaining = state["tries_left"]
    if turn_ended or result == "HIT":
        tries_remaining = 0

    # return the result to the client
    return jsonify({
        "result": result,
        "position": position,
        "tries_remaining": tries_remaining,
        "turn_ended": turn_ended,
        "game_over": state["winner"] is not None,
    })


# starting the server
# used claude with the logging.getLogger line to hide the one-line-per-request messages (the clients ask for updates often)
if __name__ == "__main__":
    # Hide the one-line-per-request messages (the clients ask for updates often)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    print("Battleship server running on http://" + host + ":" + str(port))
    print("Waiting for two players to join. Press Ctrl+C to stop.")

    # threaded=False: handle one request at a time, so no locks are needed
    app.run(host=host, port=port, debug=False, threaded=False)