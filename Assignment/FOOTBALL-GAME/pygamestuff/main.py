# Pygame client - Week 5 (game mode menu, touchdown pop-up, game-over screen)
import asyncio
import json
import math
import sys
import pygame

# the browser build is the only place a WebSocket is available
IN_BROWSER = sys.platform == "emscripten"
if IN_BROWSER:
    import platform  # in pygbag, platform.window is the browser's JavaScript "window"
    window = platform.window

# address of the server (use ws://localhost:8765 when testing on your own computer)
SERVER_URL = "ws://localhost:8765"

# initialize the game
pygame.init()

# establish window dimensions
WIDTH = 1000
HEIGHT = 500
screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Andrew's Football Game")
clock = pygame.time.Clock()
font = pygame.font.Font(None, 30)
small_font = pygame.font.Font(None, 24)
label_font = pygame.font.Font(None, 15)
big_font = pygame.font.Font(None, 96)
mid_font = pygame.font.Font(None, 48)

# field layout: a 100 yard field with a 10 yard end zone on each side (120 yards total)
FIELD_LEFT = 50
FIELD_TOP = 115
FIELD_HEIGHT = 300
YARD_PX = 7.5
END_ZONE_PX = int(10 * YARD_PX)
FIELD_WIDTH = int(120 * YARD_PX)

# play buttons sit below the field
RUN_BUTTON = pygame.Rect(340, 433, 150, 50)
PASS_BUTTON = pygame.Rect(510, 433, 150, 50)

# colors
WHITE = (255, 255, 255)
GRASS = (34, 139, 34)
BACKDROP = (20, 70, 20)
HOME_COLOR = (30, 60, 140)   # left end zone
AWAY_COLOR = (140, 30, 30)   # right end zone
BALL_COLOR = (139, 69, 19)
FIRST_DOWN_COLOR = (255, 215, 0)
BUTTON_COLOR = (30, 60, 140)
ERROR_COLOR = (255, 220, 80)
OVERLAY_COLOR = (0, 0, 0)
GOLD = (255, 215, 0)
RESULT_COLOR = (255, 215, 0)   # color of the last play text

# how long the touchdown pop-up stays on screen (milliseconds)
TOUCHDOWN_POPUP_MS = 2500

# filled in if the JavaScript bridge fails to start, so the error shows on screen
startup_error = ""


# browsers deliver WebSocket events through callbacks, so a small piece of JavaScript
# opens the connection and stores the connection status and the newest message from the
# server on the window object. the game loop below just reads those two values each frame.
def start_websocket(url):
    window.eval(f"""
        window.fb_status = 'connecting';
        window.fb_log = '';
        window.fb_ws = new WebSocket('{url}');
        window.fb_ws.onopen = function() {{ window.fb_status = 'connected'; }};
        window.fb_ws.onmessage = function(event) {{ window.fb_log += event.data + '\\n'; }};
        window.fb_ws.onerror = function() {{ window.fb_status = 'error'; }};
        window.fb_ws.onclose = function() {{ window.fb_status = 'closed'; }};
    """)


# returns the connection status and every message received so far (one JSON message per line).
# the JavaScript side appends each message to a log, so when the CPU plays quickly the client
# still sees every state, including the one that holds a touchdown.
def read_websocket():
    if not IN_BROWSER:
        return "not in browser (run with pygbag)", ""
    if startup_error:
        return "bridge error", ""
    try:
        return str(window.fb_status), str(window.fb_log)
    except Exception as e:
        return "read error", ""


# sends any message to the server as JSON. returns True if it was sent
def send_json(message):
    if not IN_BROWSER:
        return False
    payload = json.dumps(message)
    try:
        window.eval(f"window.fb_ws.send('{payload}')")
        return True
    except Exception:
        return False


# sends a play call ("run" or "pass")
def send_play_call(value):
    return send_json({"type": "play_call", "value": value})


# asks the server to start a game: mode is "cpu" or "pvp"
def send_join(mode):
    return send_json({"type": "join", "mode": mode})


# the player may only call a play when connected, holding the ball, and not already waiting.
# role is "home" or "away", whichever team this player controls
def can_call_play(status, state, waiting, role, opponent_left=False):
    return (status == "connected" and state is not None and role is not None
            and state["possession"] == role and not waiting
            and not state.get("game_over") and not opponent_left)


# the two buttons on the start menu
CPU_BUTTON = pygame.Rect(160, 250, 320, 80)
PVP_BUTTON = pygame.Rect(520, 250, 320, 80)


# returns "cpu" or "pvp" if the click landed on a menu button, otherwise None
def menu_button_at(pos):
    if CPU_BUTTON.collidepoint(pos):
        return "cpu"
    if PVP_BUTTON.collidepoint(pos):
        return "pvp"
    return None


# returns "run" or "pass" if the click landed on a button, otherwise None
def button_at(pos):
    if RUN_BUTTON.collidepoint(pos):
        return "run"
    if PASS_BUTTON.collidepoint(pos):
        return "pass"
    return None


# converts a distance from the LEFT goal line (0 to 100 yards) into an x pixel position
def yard_to_x(yard):
    return FIELD_LEFT + END_ZONE_PX + int(yard * YARD_PX)


# the server sends field_position as yards from the possessing team's OWN end zone.
# the home team moves left to right, so the away team's position is measured from the right.
def ball_yard(state):
    if state["possession"] == "home":
        return state["field_position"]
    return 100 - state["field_position"]


# draws text with its top-left corner at (x, y)
def draw_text(text, x, y, color=WHITE, fnt=None):
    surface = (fnt or font).render(text, True, color)
    screen.blit(surface, (x, y))


# draws text centered on (x, y)
def draw_centered(text, x, y, color=WHITE):
    surface = font.render(text, True, color)
    screen.blit(surface, surface.get_rect(center=(x, y)))


# draws a five-pointed star centered on (x, y) onto a surface
def draw_star(surface, color, x, y, radius):
    points = []
    for k in range(10):
        angle = -math.pi / 2 + k * math.pi / 5
        r = radius if k % 2 == 0 else radius * 0.42
        points.append((x + r * math.cos(angle), y + r * math.sin(angle)))
    pygame.draw.polygon(surface, color, points)


# draws the end zone name ("HOME" or "AWAY") sideways, the way real end zones are painted.
# rotation 90 reads from the bottom up, -90 from the top down
def draw_endzone_name(surface, word, zone_x, rotation):
    text = big_font.render(" ".join(word), True, (255, 255, 255))
    text = pygame.transform.rotate(pygame.transform.smoothscale(
        text, (int(text.get_width() * 0.55), int(text.get_height() * 0.55))), rotation)
    text.set_alpha(215)
    surface.blit(text, text.get_rect(center=(zone_x + END_ZONE_PX // 2, FIELD_TOP + FIELD_HEIGHT // 2)))


# the midfield logo: a circle split blue and red (the two teams) with a white ring and a gold star
def draw_midfield_logo(surface):
    center = (yard_to_x(50), FIELD_TOP + FIELD_HEIGHT // 2)
    radius = 44
    pygame.draw.circle(surface, HOME_COLOR, center, radius)
    surface.set_clip(pygame.Rect(center[0], FIELD_TOP, radius + 5, FIELD_HEIGHT))   # right half only
    pygame.draw.circle(surface, AWAY_COLOR, center, radius)
    surface.set_clip(None)
    pygame.draw.circle(surface, WHITE, center, radius, 4)
    pygame.draw.circle(surface, WHITE, center, radius - 11, 2)
    draw_star(surface, GOLD, center[0], center[1], radius - 14)


# builds the whole empty field once: end zones, striped grass, yard lines, hash marks,
# yard numbers, end zone names and the midfield logo. it is drawn once and reused every frame.
def build_field_surface():
    field = pygame.Surface((WIDTH, HEIGHT))
    field.fill(BACKDROP)

    # end zones
    pygame.draw.rect(field, HOME_COLOR, (FIELD_LEFT, FIELD_TOP, END_ZONE_PX, FIELD_HEIGHT))
    pygame.draw.rect(field, AWAY_COLOR, (FIELD_LEFT + FIELD_WIDTH - END_ZONE_PX, FIELD_TOP,
                                         END_ZONE_PX, FIELD_HEIGHT))

    # grass cut in alternating 10 yard stripes
    for k in range(10):
        shade = GRASS if k % 2 == 0 else (28, 124, 28)
        pygame.draw.rect(field, shade, (yard_to_x(k * 10), FIELD_TOP, int(10 * YARD_PX), FIELD_HEIGHT))

    # a line every 5 yards, thicker every 10
    for yard in range(0, 101, 5):
        thickness = 3 if yard % 10 == 0 else 1
        x = yard_to_x(yard)
        pygame.draw.line(field, WHITE, (x, FIELD_TOP), (x, FIELD_TOP + FIELD_HEIGHT), thickness)

    # hash marks every yard: two rows near the middle and small ticks along both sidelines
    for yard in range(1, 100):
        if yard % 5 == 0:
            continue
        x = yard_to_x(yard)
        for y in (FIELD_TOP + int(FIELD_HEIGHT * 0.38), FIELD_TOP + int(FIELD_HEIGHT * 0.62)):
            pygame.draw.line(field, WHITE, (x, y - 4), (x, y + 4), 1)
        pygame.draw.line(field, WHITE, (x, FIELD_TOP), (x, FIELD_TOP + 7), 1)
        pygame.draw.line(field, WHITE, (x, FIELD_TOP + FIELD_HEIGHT - 7), (x, FIELD_TOP + FIELD_HEIGHT), 1)

    # yard numbers (10, 20, 30, 40, 50, 40, 30, 20, 10) along both sides, the bottom ones upside down
    for yard in range(10, 100, 10):
        label = small_font.render(str(min(yard, 100 - yard)), True, WHITE)
        x = yard_to_x(yard)
        field.blit(label, label.get_rect(center=(x, FIELD_TOP + FIELD_HEIGHT - 30)))
        field.blit(pygame.transform.rotate(label, 180), label.get_rect(center=(x, FIELD_TOP + 30)))

    draw_endzone_name(field, "HOME", FIELD_LEFT, 90)
    draw_endzone_name(field, "AWAY", FIELD_LEFT + FIELD_WIDTH - END_ZONE_PX, -90)
    draw_midfield_logo(field)

    # outline around the whole field
    pygame.draw.rect(field, WHITE, (FIELD_LEFT, FIELD_TOP, FIELD_WIDTH, FIELD_HEIGHT), 3)
    return field


field_surface = None   # built the first time the field is drawn


def draw_field():
    global field_surface
    if field_surface is None:
        field_surface = build_field_surface()
    screen.blit(field_surface, (0, 0))


# ---------------------------------------------------------------------------
# Player sprites. They are drawn with code (no image files), and every sprite
# comes from make_player_image(), so PNG files could be swapped in later.
# ---------------------------------------------------------------------------
SPRITE_W = 30
SPRITE_H = 40
SPRITE_SCALE = 1.5   # the player is drawn at 30 x 40 and enlarged so it is easy to see


# draws one player (legs, jersey with a position label, helmet) onto a small transparent surface.
# facing is 1 for a player looking right and -1 for a player looking left
def make_player_image(label, color, facing):
    image = pygame.Surface((SPRITE_W, SPRITE_H), pygame.SRCALPHA)
    helmet = tuple(max(0, value - 45) for value in color)

    pygame.draw.rect(image, WHITE, (8, 28, 5, 11))      # legs
    pygame.draw.rect(image, WHITE, (17, 28, 5, 11))
    pygame.draw.rect(image, color, (5, 14, 20, 16), border_radius=5)       # jersey
    pygame.draw.rect(image, WHITE, (5, 14, 20, 16), 2, border_radius=5)

    center_x = 15 + facing * 2                           # the helmet leans the way the player faces
    pygame.draw.circle(image, helmet, (center_x, 9), 8)
    pygame.draw.circle(image, WHITE, (center_x, 9), 8, 2)
    pygame.draw.line(image, WHITE, (center_x + facing * 3, 11), (center_x + facing * 8, 11), 2)  # face mask

    text = label_font.render(label, True, WHITE)
    image.blit(text, text.get_rect(center=(15, 22)))
    return pygame.transform.scale(image, (int(SPRITE_W * SPRITE_SCALE), int(SPRITE_H * SPRITE_SCALE)))


# Base class for every player on the field. Each position below is a subclass that only
# fills in its label, which side of the ball it plays on, and where it lines up.
class PlayerSprite(pygame.sprite.Sprite):
    label = "?"
    side = "offense"    # "offense" lines up behind the ball, "defense" in front of it
    distance = 0.0      # yards from the ball along the field
    lane = 0.0          # across the field: -1 is the top sideline, +1 the bottom sideline
    speed = 7.0         # how quickly it slides to its spot (bigger is faster)

    def __init__(self, team, color):
        super().__init__()
        self.team = team                                   # "home" or "away"
        self.images = {1: make_player_image(self.label, color, 1),
                       -1: make_player_image(self.label, color, -1)}
        self.facing = 1
        self.image = self.images[1]
        self.rect = self.image.get_rect()
        self.x = self.y = 0.0               # where the sprite is drawn
        self.target_x = self.target_y = 0.0  # where it is heading
        self.visible = False
        self.moving = False

    # works out the spot for the current ball position. direction is 1 when the offense drives right
    def set_target(self, ball_yards, direction):
        along = -direction * self.distance if self.side == "offense" else direction * self.distance
        self.target_x = yard_to_x(ball_yards + along)
        self.target_y = FIELD_TOP + FIELD_HEIGHT / 2 + self.lane * (FIELD_HEIGHT / 2 - 30)
        self.facing = direction if self.side == "offense" else -direction
        self.image = self.images[self.facing]

    def snap(self):
        self.x, self.y = self.target_x, self.target_y

    # slides a little closer to the target spot each frame
    def update(self, dt):
        step = min(1.0, self.speed * dt)
        self.x += (self.target_x - self.x) * step
        self.y += (self.target_y - self.y) * step
        self.moving = abs(self.target_x - self.x) > 1 or abs(self.target_y - self.y) > 1


class QuarterBackSprite(PlayerSprite):
    label, side, distance, lane, speed = "QB", "offense", 4.0, 0.0, 6.0

class RunningBackSprite(PlayerSprite):
    label, side, distance, lane, speed = "RB", "offense", 7.0, 0.3, 7.0

class WideReceiverSprite(PlayerSprite):
    label, side, distance, lane, speed = "WR", "offense", 0.5, -0.7, 9.0

class DefLineSprite(PlayerSprite):
    label, side, distance, lane, speed = "DL", "defense", 3.5, 0.0, 5.0

class LineBackerSprite(PlayerSprite):
    label, side, distance, lane, speed = "LB", "defense", 7.0, -0.25, 6.0

class CornerBackSprite(PlayerSprite):
    label, side, distance, lane, speed = "CB", "defense", 5.0, -0.7, 8.0


# Owns every sprite and the ball. The server sends a new game state, set_state() decides where
# everyone should stand, and update()/draw() slide them there and paint them each frame.
class FieldAnimation:
    BALL_SPEED = 7.0

    def __init__(self):
        self.players = {}
        for team, color in (("home", HOME_COLOR), ("away", AWAY_COLOR)):
            self.players[team] = [QuarterBackSprite(team, color), RunningBackSprite(team, color),
                                  WideReceiverSprite(team, color), DefLineSprite(team, color),
                                  LineBackerSprite(team, color), CornerBackSprite(team, color)]
        self.ball_yards = 25.0
        self.target_yards = 25.0
        self.possession = None
        self.clock = 0.0

    def all_players(self):
        return self.players["home"] + self.players["away"]

    # a new state arrived: the team with the ball lines up on offense, the other on defense
    def set_state(self, state):
        yards = ball_yard(state)
        direction = 1 if state["possession"] == "home" else -1
        snap = self.possession != state["possession"]    # a change of possession jumps, it doesn't slide
        self.possession = state["possession"]
        self.target_yards = yards

        for team, team_players in self.players.items():
            for player in team_players:
                on_offense = team == state["possession"]
                player.visible = (player.side == "offense") == on_offense
                player.set_target(yards, direction)
                if snap:
                    player.snap()
        if snap:
            self.ball_yards = yards

    def update(self, dt):
        self.clock += dt
        self.ball_yards += (self.target_yards - self.ball_yards) * min(1.0, self.BALL_SPEED * dt)
        for player in self.all_players():
            if player.visible:
                player.update(dt)

    def draw(self):
        mid_y = FIELD_TOP + FIELD_HEIGHT // 2
        # draw from the top of the field down so players lower on the screen are in front
        for player in sorted((p for p in self.all_players() if p.visible), key=lambda p: p.y):
            bob = math.sin(self.clock * 25) * 2 if player.moving else 0   # a little run bounce
            pygame.draw.ellipse(screen, (15, 80, 15), (player.x - 17, player.y + 24, 34, 11))  # shadow
            player.rect.center = (int(player.x), int(player.y + bob))
            screen.blit(player.image, player.rect)

        ball_x = yard_to_x(self.ball_yards)
        pygame.draw.ellipse(screen, BALL_COLOR, (ball_x - 13, mid_y - 8, 26, 16))
        pygame.draw.ellipse(screen, WHITE, (ball_x - 13, mid_y - 8, 26, 16), 2)


# draws the first down line, the players and ball, and the scoreboard
def draw_state(state, anim=None):
    yard = ball_yard(state)
    mid_y = FIELD_TOP + FIELD_HEIGHT // 2

    # yellow first down line: the home team drives right, the away team drives left
    direction = 1 if state["possession"] == "home" else -1
    first_down_yard = max(0, min(100, yard + direction * state["yards_to_go"]))
    x_first = yard_to_x(first_down_yard)
    pygame.draw.line(screen, FIRST_DOWN_COLOR, (x_first, FIELD_TOP), (x_first, FIELD_TOP + FIELD_HEIGHT), 3)

    if anim is not None:
        anim.draw()
    else:
        ball_x = yard_to_x(yard)
        pygame.draw.ellipse(screen, BALL_COLOR, (ball_x - 13, mid_y - 8, 26, 16))
        pygame.draw.ellipse(screen, WHITE, (ball_x - 13, mid_y - 8, 26, 16), 2)
    draw_hud(state)


# draws one scoreboard box: team name, score, and a gold outline if that team has the ball
def draw_score_box(rect, name, score, has_ball, color):
    pygame.draw.rect(screen, color, rect, border_radius=8)
    pygame.draw.rect(screen, GOLD if has_ball else WHITE, rect, 4 if has_ball else 2, border_radius=8)
    draw_centered_font(name, small_font, rect.centerx, rect.y + 16)
    draw_centered_font(str(score), mid_font, rect.centerx, rect.y + 48)


# the scoreboard along the top: home score, quarter + down and distance, away score
def draw_hud(state):
    home_ball = state["possession"] == "home"
    draw_score_box(pygame.Rect(50, 28, 200, 70), state["teams"]["home"],
                   state["score"]["home"], home_ball, HOME_COLOR)
    draw_score_box(pygame.Rect(750, 28, 200, 70), state["teams"]["away"],
                   state["score"]["away"], not home_ball, AWAY_COLOR)

    # center: quarter, then the down and distance
    ordinal = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}.get(state["down"], f"{state['down']}th")
    draw_centered_font(f"Q{state['quarter']}", mid_font, WIDTH // 2, 40)
    draw_centered_font(f"{ordinal} & {state['yards_to_go']}", mid_font, WIDTH // 2, 71)

    # the result of the most recent play, in a few words
    if state.get("result"):
        draw_centered_font(state["result"], small_font, WIDTH // 2, 100, RESULT_COLOR)


# draws one button with its keyboard shortcut
def draw_button(rect, label):
    pygame.draw.rect(screen, BUTTON_COLOR, rect, border_radius=8)
    pygame.draw.rect(screen, WHITE, rect, 2, border_radius=8)
    draw_centered(label, rect.centerx, rect.centery)


# draws the area below the field: buttons on the player's turn, a message otherwise
def draw_controls(status, state, waiting, view):
    if state is None or view["opponent_left"]:
        return
    if can_call_play(status, state, waiting, view["role"]):
        draw_button(RUN_BUTTON, "Run (R)")
        draw_button(PASS_BUTTON, "Pass (P)")
    elif state.get("game_over"):
        draw_centered("Final whistle!", WIDTH // 2, 458)
    elif waiting:
        draw_centered("Play sent, waiting for the server...", WIDTH // 2, 458)
    elif state["possession"] != view["role"]:
        who = "The CPU" if view["mode"] == "cpu" else "Your opponent"
        draw_centered(f"{who} is playing...", WIDTH // 2, 458)


# draws a centered line of text in any font
def draw_centered_font(text, fnt, x, y, color=WHITE):
    surface = fnt.render(text, True, color)
    screen.blit(surface, surface.get_rect(center=(x, y)))


# draws the touchdown pop-up banner over the field
def draw_touchdown_popup(popup):
    banner = pygame.Surface((WIDTH, 170), pygame.SRCALPHA)
    banner.fill((0, 0, 0, 190))
    screen.blit(banner, (0, 140))
    color = HOME_COLOR if popup["team"] == "home" else AWAY_COLOR
    pygame.draw.rect(screen, color, (0, 140, WIDTH, 8))
    pygame.draw.rect(screen, color, (0, 302, WIDTH, 8))
    draw_centered_font("TOUCHDOWN!", big_font, WIDTH // 2, 205, GOLD)
    draw_centered_font(f"{popup['team_name']} scores  (+7)", mid_font, WIDTH // 2, 265)


# draws the final score screen when the game has ended
def draw_game_over(state, role):
    cover = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    cover.fill((0, 0, 0, 215))
    screen.blit(cover, (0, 0))
    draw_centered_font("GAME OVER", big_font, WIDTH // 2, 130, GOLD)
    home, away = state["teams"]["home"], state["teams"]["away"]
    draw_centered_font(f"{home} {state['score']['home']}   -   {state['score']['away']} {away}",
                       mid_font, WIDTH // 2, 235)
    if state["winner"] == "tie":
        result = "It's a tie!"
    elif role is not None:
        result = "You win!" if state["winner"] == role else "You lose"
    else:
        result = f"{state['teams'][state['winner']]} wins!"
    draw_centered_font(result, mid_font, WIDTH // 2, 305, GOLD)
    draw_centered_font("Refresh the page to play again", font, WIDTH // 2, 395)


# how long the "Connected" message stays on screen after the connection opens (milliseconds)
CONNECTED_MSG_MS = 2500


# decides what the connection message should say, if anything.
# returns (text, color, is_problem), or None when there is nothing to show
def connection_message(status, ever_connected, since_connected, game_finished):
    if status == "connected":
        if since_connected < CONNECTED_MSG_MS:
            return "Connected", (120, 230, 120), False   # shown once, at start-up
        return None
    if status == "connecting":
        return "Connecting to the server...", WHITE, False
    if status in ("closed", "error") and ever_connected:
        if game_finished:
            return None   # the game ended normally, so a closed connection is not a problem
        return "Connection lost - the connection to the server was disrupted", (255, 120, 120), True
    if status in ("closed", "error"):
        return "Could not connect to the server", (255, 120, 120), True
    return status, WHITE, False


# draws the connection message in the top-left corner, with a bigger notice for a real problem
def draw_connection_message(message):
    if message is None:
        return
    text, color, is_problem = message
    if is_problem:
        bar = pygame.Surface((WIDTH, 20))
        bar.fill((120, 20, 20))
        screen.blit(bar, (0, 0))
        draw_centered_font(text, small_font, WIDTH // 2, 10, WHITE)
        box = pygame.Surface((560, 90), pygame.SRCALPHA)
        box.fill((0, 0, 0, 200))
        screen.blit(box, (WIDTH // 2 - 280, FIELD_TOP + FIELD_HEIGHT // 2 - 45))
        draw_centered_font("Connection lost", mid_font, WIDTH // 2, FIELD_TOP + FIELD_HEIGHT // 2 - 12, color)
        draw_centered_font("Restart the server, then refresh the page", small_font,
                           WIDTH // 2, FIELD_TOP + FIELD_HEIGHT // 2 + 22)
    else:
        draw_text(text, 50, 4, color, small_font)


# draws a red bar across the top and a box over the field (used for "opponent left")
def draw_notice(bar_text, title, subtitle):
    bar = pygame.Surface((WIDTH, 20))
    bar.fill((120, 20, 20))
    screen.blit(bar, (0, 0))
    draw_centered_font(bar_text, small_font, WIDTH // 2, 10, WHITE)
    box = pygame.Surface((560, 90), pygame.SRCALPHA)
    box.fill((0, 0, 0, 200))
    screen.blit(box, (WIDTH // 2 - 280, FIELD_TOP + FIELD_HEIGHT // 2 - 45))
    draw_centered_font(title, mid_font, WIDTH // 2, FIELD_TOP + FIELD_HEIGHT // 2 - 12, (255, 120, 120))
    draw_centered_font(subtitle, small_font, WIDTH // 2, FIELD_TOP + FIELD_HEIGHT // 2 + 22)


# draws the start menu: pick Human vs CPU or Human vs Human
def draw_menu(status):
    draw_field()
    cover = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    cover.fill((0, 0, 0, 170))
    screen.blit(cover, (0, 0))
    draw_centered_font("Andrew's Football Game", big_font, WIDTH // 2, 120, GOLD)
    draw_centered_font("Choose a game mode", mid_font, WIDTH // 2, 200)
    for rect, label, key in ((CPU_BUTTON, "Human vs CPU", "1"), (PVP_BUTTON, "Human vs Human", "2")):
        pygame.draw.rect(screen, BUTTON_COLOR, rect, border_radius=10)
        pygame.draw.rect(screen, WHITE, rect, 3, border_radius=10)
        draw_centered_font(label, mid_font, rect.centerx, rect.centery - 8)
        draw_centered_font(f"(press {key})", small_font, rect.centerx, rect.centery + 22)
    if status != "connected":
        draw_centered_font("Waiting for the server connection...", small_font, WIDTH // 2, 380)


# draws one full frame. view holds what this client knows about its own game:
# mode_chosen, mode ("cpu" or "pvp"), role ("home" or "away"), opponent_left
def draw_screen(status, state, view, waiting=False, error="", popup=None, connection=None, anim=None):
    if not view["mode_chosen"]:
        draw_menu(status)
        draw_connection_message(connection)
        pygame.display.flip()
        return

    draw_field()
    if state is None:
        if view["mode"] == "pvp" and view["role"] is not None:
            draw_centered_font("Waiting for an opponent to join...", mid_font, WIDTH // 2, 235)
            draw_centered_font("Open this page in a second browser tab and choose Human vs Human",
                               small_font, WIDTH // 2, 275)
        else:
            draw_centered_font("Starting the game...", mid_font, WIDTH // 2, 250)
    else:
        draw_state(state, anim)
        # which team this player controls
        if view["role"] is not None:
            team = state["teams"][view["role"]]
            color = "blue" if view["role"] == "home" else "red"
            label = small_font.render(f"You are {team} ({color})", True, WHITE)
            screen.blit(label, label.get_rect(topright=(WIDTH - 50, 4)))
    draw_controls(status, state, waiting, view)
    if error:
        draw_centered_font(error, small_font, WIDTH // 2, 11, ERROR_COLOR)
    draw_connection_message(connection)
    if view["opponent_left"] and not (state and state.get("game_over")):
        draw_notice("Your opponent disconnected", "Opponent left",
                    "Refresh the page to start a new game")
    if popup:
        draw_touchdown_popup(popup)
    if state is not None and state.get("game_over") and not popup:
        draw_game_over(state, view["role"])
    pygame.display.flip()


async def main():
    global startup_error

    # open the connection once, before the loop starts
    if IN_BROWSER:
        try:
            start_websocket(SERVER_URL)
        except Exception as e:
            startup_error = str(e)

    state = None        # the newest game state received from the server
    anim = FieldAnimation()   # the player sprites and the ball
    dt = 1 / 60               # seconds since the last frame
    view = {"mode_chosen": False, "mode": None, "role": None, "opponent_left": False}
    ever_connected = False   # becomes True the first time the connection opens
    connected_at = 0         # when it opened (in milliseconds)
    seen = 0            # how many messages from the server we have already handled
    popups = []         # touchdown pop-ups waiting to be shown, oldest first
    popup = None        # the pop-up on screen right now
    popup_until = 0     # when to take it down (in milliseconds)
    waiting = False     # True after a play call is sent, until the server answers
    error = ""          # the newest error message from the server
    error_until = 0     # when to stop showing it (in milliseconds)

    # set to true by default
    running = True
    while running:
        status, log = read_websocket()

        # remember when the connection first opened, for the one-time "Connected" message
        if status == "connected" and not ever_connected:
            ever_connected = True
            connected_at = pygame.time.get_ticks()

        # handle every message we have not seen yet, in order (one JSON message per line)
        lines = [line for line in log.split("\n") if line]
        for line in lines[seen:]:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("type") == "state":
                state = message
                anim.set_state(state)     # tell the sprites where to move
                waiting = False
                # a touchdown event is queued so every one gets its own pop-up
                if message.get("event") and message["event"].get("type") == "touchdown":
                    popups.append(message["event"])
            elif message.get("type") == "assigned":
                view["role"] = message["role"]       # which team this player controls
                view["mode"] = message["mode"]
            elif message.get("type") == "opponent_left":
                view["opponent_left"] = True
                waiting = False
            elif message.get("type") == "error":
                error = message.get("value", "")
                error_until = pygame.time.get_ticks() + 2500
                waiting = False
        seen = len(lines)

        # show the next queued touchdown pop-up when the current one has timed out
        now = pygame.time.get_ticks()
        if popup and now > popup_until:
            popup = None
        if popup is None and popups:
            popup = popups.pop(0)
            popup_until = now + TOUCHDOWN_POPUP_MS

        if error and pygame.time.get_ticks() > error_until:
            error = ""

        for event in pygame.event.get():
            # if quit, quit the game
            if event.type == pygame.QUIT:
                running = False

            # the start menu: choose a game mode once
            if not view["mode_chosen"]:
                choice = None
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    choice = menu_button_at(event.pos)
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_1:
                        choice = "cpu"
                    elif event.key == pygame.K_2:
                        choice = "pvp"
                if choice and status == "connected" and send_join(choice):
                    view["mode_chosen"] = True
                    view["mode"] = choice
                continue

            # work out which play (if any) the player asked for
            play_call = None
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                play_call = button_at(event.pos)
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_r:
                    play_call = "run"
                elif event.key == pygame.K_p:
                    play_call = "pass"

            # send it only if it's the player's turn
            if play_call and can_call_play(status, state, waiting, view["role"], view["opponent_left"]):
                if send_play_call(play_call):
                    waiting = True

        finished = state is not None and state.get("game_over")
        connection = connection_message(status, ever_connected,
                                        pygame.time.get_ticks() - connected_at, finished)
        anim.update(dt)
        draw_screen(status, state, view, waiting, error, popup, connection, anim)

        dt = clock.tick(60) / 1000
        await asyncio.sleep(0)  # required for the browser build
    # quit the game if no longer running
    pygame.quit()


# run main
asyncio.run(main())