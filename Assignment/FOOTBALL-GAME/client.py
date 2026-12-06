# client.py
# Checks server.py without Pygbag or a browser.
# Run server.py in one terminal, then run this in another.
# It sends play calls the way the browser will and prints every state the server sends back.

import asyncio
import json
import websockets

# prints one state on a single line
def show(state):
    print(f"  play #{state['plays_played']:>2} | {state['possession']:>4} ball | "
          f"down {state['down']} & {state['yards_to_go']:>2} | "
          f"field position {state['field_position']:>3} | "
          f"score {state['score']['home']}-{state['score']['away']}")


# reads messages until the ball is back with the home team and it's their turn again
async def read_until_home_turn(ws, plays_before):
    while True:
        message = json.loads(await ws.recv())
        if message["type"] == "error":
            print("  error from server:", message["value"])
            return message
        show(message)
        if message["possession"] == "home" and message["plays_played"] > plays_before:
            return message


async def main():
    async with websockets.connect("ws://localhost:8765") as ws:
        state = json.loads(await ws.recv())
        print("Connected. Starting state:")
        show(state)

        for call in ["run", "pass", "run", "pass", "run", "run", "pass", "pass"]:
            print(f"\nSending play call: {call}")
            await ws.send(json.dumps({"type": "play_call", "value": call}))
            state = await read_until_home_turn(ws, state["plays_played"])

        print("\nSending an invalid play call: kick")
        await ws.send(json.dumps({"type": "play_call", "value": "kick"}))
        await read_until_home_turn(ws, state["plays_played"])


asyncio.run(main())