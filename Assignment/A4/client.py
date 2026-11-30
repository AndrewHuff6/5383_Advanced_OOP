"""
   To run this game, follow these steps:
    1. Start the server in one terminal:
     python server.py
    2. Start two clients in separate terminals:
     python client.py
    3. The clients will ask for your input to place ships and attack. Follow the prompts.
"""

import argparse
import json
import os
import random
import re
import sys
import time

import requests

grid = 7
columns = "ABCDEFG"
poll = 1.0  # how often to ask the server for updates while waiting
position = re.compile(rf"([{columns}])([1-{grid}])", re.IGNORECASE)

# send one HTTP request. Returns (ok, json_data).
def api(method, base_url, path, payload=None):
    try:
        response = requests.request(method, base_url + path, json=payload, timeout=5)
    except requests.exceptions.RequestException:
        print(f"\nCannot reach the server at {base_url}. Is server.py running?")
        sys.exit(1)
    try:
        data = response.json()
    except ValueError:
        data = {"error": f"Unexpected server response (HTTP {response.status_code})."}
    return response.ok, data


# displaying the boards and messages to the user

# clear the terminal screen
def clear_screen():
    os.system("cls" if os.name == "nt" else "clear")

# returns a grid filled with "?" (unknown)
def blank_grid():
    return [["?"] * grid for _ in range(grid)]

# renders the two grids and messages to the user
def render(player, status_text, tries_text, your_grid, opponent_grid, last_attack, message):
    clear_screen()
    print(f"========== BATTLESHIP - PLAYER {player} ==========")
    print(f"Status: {status_text}    {tries_text}".rstrip())
    print()
    print(f"{'YOUR GRID':^15}      {'OPPONENT GRID':^15}")
    header = "  " + " ".join(columns)
    print(f"{header}      {header}")
    for row in range(grid):
        left = f"{row + 1} " + " ".join(your_grid[row])
        right = f"{row + 1} " + " ".join(opponent_grid[row])
        print(f"{left}      {right}")
    print("S = Your Ship | ? = Unknown | X = Miss | H = Hit")
    print()
    if last_attack:
        who = "You" if last_attack["player"] == player else f"Player {last_attack['player']}"
        print(f"Last attack: {who} attacked {last_attack['position']} - {last_attack['result']}")
    if message:
        print(message)

# informs the client of the current attack result, whether the turn ended, and whether the game is over
def describe_result(result, opponent):
    position = result["position"]
    if result["game_over"]:
        return f"Result: HIT at {position}! You sank the opponent's ship!"
    if result["turn_ended"]:
        return f"Result: MISS at {position}! Waiting for Player {opponent}..."
    return f"Result: MISS at {position}! {result['tries_remaining']} tries remaining."


# positions

# returns the position in uppercase if valid, or None if invalid
def ask_position(prompt):
    while True:
        text = input(prompt).strip().upper()
        if position.fullmatch(text):
            return text
        print(f"Invalid position. Use a letter A-{columns[-1]} and a number 1-{grid} (e.g., D4).")

# returns a random position in the grid
def random_position():
    return f"{random.choice(columns)}{random.randint(1, grid)}"

# pick a random position that has not been attacked yet
def computer_target(opponent_grid):
    choices = [
        f"{columns[col]}{row + 1}"
        for row in range(grid)
        for col in range(grid)
        if opponent_grid[row][col] == "?"
    ]
    return random.choice(choices)


# handling different phases of the game

# places the ship for the player, either by asking the user or randomly
def place_ship(base_url, player, mode):
    while True:
        if mode == "human":
            render(player, "Place your ship", "", blank_grid(), blank_grid(), None, "")
            position = ask_position("Place your ship (e.g., D4): ")
        else:
            position = random_position()
        ok, data = api("POST", base_url, "/place", {"player": player, "position": position})
        if ok:
            print(f"{data['message']} Waiting for the opponent to be ready...")
            return
        print(f"Error: {data['error']}")
        time.sleep(1)

# waits for the game to start (both players have placed their ships)
def wait_for_game_start(base_url):
    while True:
        _, status = api("GET", base_url, "/status")
        if status["phase"] in ("playing", "finished"):
            return
        time.sleep(poll)

# plays the game loop, alternating turns between the two players
def game_loop(base_url, player, mode, delay):
    opponent = 2 if player == 1 else 1
    message = ""
    last_key = None  # used to redraw the waiting screen only when something changed

    while True:
        # Three simple GET requests: game status, tries, and the boards.
        _, status = api("GET", base_url, "/status")
        _, tries = api("GET", base_url, f"/tries/{player}")
        _, board = api("GET", base_url, f"/board/{player}")
        your_grid, opponent_grid = board["your_grid"], board["opponent_grid"]
        last_attack = status["last_attack"]

        if status["phase"] == "finished":
            winner = status["winner"]
            if winner != player:
                message = ""
            render(player, "GAME OVER", "", your_grid, opponent_grid, last_attack, message)
            if winner == player:
                print("\n*** YOU WIN! ***")
            else:
                print(f"\n*** You lose. Player {winner} sank your ship. ***")
            return

        if tries["is_your_turn"]:
            tries_text = f"Tries Remaining: {tries['tries_remaining']}/{tries['max_tries']}"
            render(player, "Your Turn", tries_text, your_grid, opponent_grid, last_attack, message)
            if mode == "human":
                target = ask_position("Enter target position (e.g., D4): ")
            else:
                time.sleep(delay)
                target = computer_target(opponent_grid)
                print(f"Computer attacks {target}")
            ok, result = api("POST", base_url, "/attack", {"player": player, "position": target})
            if ok:
                message = describe_result(result, opponent)
            else:
                message = f"Error: {result['error']}"
            last_key = None
            continue

        key = json.dumps([your_grid, opponent_grid, last_attack, message])
        if key != last_key:
            render(player, f"Waiting for Player {status['current_turn']}", "",
                   your_grid, opponent_grid, last_attack, message)
            last_key = key
        time.sleep(poll)


# get the mode (human or computer) from the user if not specified on the command line
def ask_mode():
    while True:
        choice = input("Control this player manually or by computer? [H/C]: ").strip().upper()
        if choice in ("H", "C"):
            return "human" if choice == "H" else "computer"

# main
def main():
    parser = argparse.ArgumentParser(description="Battleship client")
    args = parser.parse_args()

    base_url = args.server.rstrip("/")
    mode = args.mode or ask_mode()

    ok, data = api("POST", base_url, "/join")
    if not ok:
        print(f"Could not join: {data['error']}")
        sys.exit(1)
    player = data["player"]
    print(f"Joined as Player {player} ({mode}).")

    place_ship(base_url, player, mode)
    wait_for_game_start(base_url)
    game_loop(base_url, player, mode, args.delay)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nSession Terminated. Restart the client to play again.")