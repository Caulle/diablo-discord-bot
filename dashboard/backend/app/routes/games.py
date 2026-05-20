from __future__ import annotations

import html
import logging

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from app.config import get_settings
from app.services.flappy_rewards import claim_flappy_reward, format_money
from app.services.game_tokens import GameTokenError, verify_game_token
from app.services.session_tokens import get_access_token, get_token_user


router = APIRouter(tags=["games"])
logger = logging.getLogger("dashboard.games")


class FlappyClaimRequest(BaseModel):
    token: str = Field(min_length=20, max_length=1024)
    score: int = Field(ge=0, le=10_000)


class FlappyClaimResponse(BaseModel):
    reward: int
    balance: int
    balance_text: str
    already_claimed: bool


@router.get("/games/flappy", response_class=HTMLResponse)
async def flappy_game(request: Request) -> HTMLResponse:
    base_url = str(request.base_url).rstrip("/")
    page = (
        FLAPPY_PAGE_HTML.replace("__BASE_URL__", html.escape(base_url, quote=True))
        .replace("__CANONICAL_URL__", html.escape(f"{base_url}/games/flappy", quote=True))
    )
    return HTMLResponse(
        page,
        headers={
            "Cache-Control": "no-store",
            "X-Frame-Options": "SAMEORIGIN",
        },
    )


@router.get("/games/flappy/card.svg")
async def flappy_card() -> Response:
    return Response(content=FLAPPY_CARD_SVG, media_type="image/svg+xml")


@router.post("/api/games/flappy/claim", response_model=FlappyClaimResponse)
async def claim_flappy(payload: FlappyClaimRequest, request: Request) -> FlappyClaimResponse:
    bot_token = get_settings().discord_bot_token.get_secret_value()
    if not bot_token:
        logger.error("Flappy claim rejected because DISCORD_BOT_TOKEN is missing.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Game reward service is not configured.",
        )

    try:
        token_payload = verify_game_token(token=payload.token, secret=bot_token)
    except GameTokenError as exc:
        logger.warning("Flappy claim rejected: %s", exc)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid game session.") from exc

    current_user = _get_authenticated_user(request)
    if current_user is None:
        logger.warning("Flappy claim rejected: missing dashboard auth")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Discord login required.")

    if str(current_user.get("id")) != str(token_payload.user_id):
        logger.warning(
            "Flappy claim rejected: user mismatch token_user=%s auth_user=%s",
            token_payload.user_id,
            current_user.get("id"),
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This game session belongs to another Discord account.",
        )

    result = await claim_flappy_reward(
        guild_id=token_payload.guild_id,
        user_id=token_payload.user_id,
        nonce=token_payload.nonce,
        score=payload.score,
    )
    return FlappyClaimResponse(
        reward=result.reward,
        balance=result.balance,
        balance_text=format_money(result.balance),
        already_claimed=result.already_claimed,
    )


def _get_authenticated_user(request: Request) -> dict[str, object] | None:
    user = request.session.get("user")
    token_key = request.session.get("discord_access_token_key") or request.headers.get(
        "x-dashboard-session"
    )
    if user and get_access_token(token_key):
        return dict(user)

    header_user = get_token_user(token_key)
    if header_user:
        request.session["user"] = header_user
        request.session["discord_access_token_key"] = token_key
        return dict(header_user)

    return None


FLAPPY_CARD_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="630" viewBox="0 0 1200 630">
<defs>
  <linearGradient id="bg" x1="0" x2="1" y1="0" y2="1">
    <stop offset="0%" stop-color="#130b22"/>
    <stop offset="45%" stop-color="#4a1029"/>
    <stop offset="100%" stop-color="#f25f2c"/>
  </linearGradient>
</defs>
<rect width="1200" height="630" fill="url(#bg)"/>
<circle cx="930" cy="140" r="190" fill="#ffd166" opacity=".18"/>
<path d="M0 500 C220 420 360 540 560 470 C760 395 900 500 1200 425 L1200 630 L0 630 Z" fill="#120716" opacity=".75"/>
<text x="90" y="250" fill="#fff6e5" font-family="Verdana, sans-serif" font-size="86" font-weight="700">Flappy Demon</text>
<text x="94" y="330" fill="#ffd166" font-family="Verdana, sans-serif" font-size="36">Pule os obstaculos. Ganhe moedas.</text>
<text x="94" y="395" fill="#ffffff" font-family="Verdana, sans-serif" font-size="28">Abra pelo comando d_flappy</text>
<g transform="translate(850 300)">
  <circle cx="0" cy="0" r="58" fill="#ff4d4d"/>
  <path d="M-20 -50 L-70 -105 L-42 -28 Z" fill="#ff9f1c"/>
  <path d="M20 -50 L75 -105 L42 -28 Z" fill="#ff9f1c"/>
  <circle cx="-18" cy="-10" r="9" fill="#fff"/>
  <circle cx="18" cy="-10" r="9" fill="#fff"/>
  <path d="M-22 28 Q0 48 22 28" stroke="#24040b" stroke-width="9" fill="none" stroke-linecap="round"/>
</g>
</svg>"""


FLAPPY_PAGE_HTML = """<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
  <title>Flappy Demon</title>
  <meta name="description" content="Jogue Flappy Demon no navegador e ganhe moedas por obstaculo ultrapassado." />
  <meta name="theme-color" content="#ef4444" />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="Diablo Bot" />
  <meta property="og:title" content="Flappy Demon" />
  <meta property="og:description" content="Pule os obstaculos no navegador. Cada obstaculo vale 1 moeda." />
  <meta property="og:url" content="__CANONICAL_URL__" />
  <meta property="og:image" content="__BASE_URL__/games/flappy/card.svg" />
  <style>
    :root {
      color-scheme: dark;
      --bg: #0f0716;
      --panel: rgba(27, 14, 37, .78);
      --text: #fff8ea;
      --muted: #f4cbb2;
      --hot: #ff4d4d;
      --gold: #ffd166;
      --pipe: #1dd1a1;
    }
    * { box-sizing: border-box; }
    html, body {
      margin: 0;
      min-height: 100%;
      background:
        radial-gradient(circle at 20% 15%, rgba(255, 209, 102, .18), transparent 30%),
        radial-gradient(circle at 85% 10%, rgba(255, 77, 77, .2), transparent 34%),
        linear-gradient(135deg, #12071d, #2a0d25 52%, #512117);
      color: var(--text);
      font-family: "Trebuchet MS", Verdana, sans-serif;
      overflow-x: hidden;
      overflow-y: auto;
      user-select: none;
    }
    .shell {
      width: min(100vw, 1120px);
      min-height: 100dvh;
      margin: 0 auto;
      padding: clamp(12px, 2vw, 22px);
      display: grid;
      grid-template-rows: auto auto auto;
      gap: 14px;
    }
    header, footer {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
    }
    h1 {
      margin: 0;
      letter-spacing: -1px;
      font-size: clamp(30px, 7vw, 72px);
      line-height: .9;
      text-shadow: 0 8px 30px rgba(0, 0, 0, .42);
    }
    .subtitle {
      margin: 8px 0 0;
      color: var(--muted);
      font-weight: 700;
      font-size: clamp(14px, 2.4vw, 19px);
    }
    .scoreboard {
      min-width: 168px;
      padding: 12px 16px;
      border: 1px solid rgba(255, 255, 255, .16);
      border-radius: 18px;
      background: var(--panel);
      box-shadow: 0 16px 40px rgba(0, 0, 0, .26);
      text-align: right;
      backdrop-filter: blur(12px);
    }
    .scoreboard strong {
      display: block;
      color: var(--gold);
      font-size: clamp(32px, 7vw, 58px);
      line-height: .9;
    }
    .top-status {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      min-width: min(390px, 100%);
    }
    .status-pill {
      min-height: 52px;
      padding: 10px 12px;
      border: 1px solid rgba(255, 255, 255, .15);
      border-radius: 16px;
      background: var(--panel);
      box-shadow: 0 16px 40px rgba(0, 0, 0, .18);
      backdrop-filter: blur(12px);
    }
    .status-pill span {
      display: block;
      color: var(--muted);
      font-size: 12px;
      font-weight: 900;
      letter-spacing: .04em;
      text-transform: uppercase;
    }
    .status-pill strong {
      display: block;
      margin-top: 3px;
      overflow: hidden;
      color: var(--text);
      font-size: 15px;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .status-pill[data-state="online"] strong,
    .status-pill[data-state="authenticated"] strong {
      color: #7dffcf;
    }
    .status-pill[data-state="offline"] strong,
    .status-pill[data-state="guest"] strong {
      color: #ffb4a8;
    }
    .auth-actions {
      grid-column: 1 / -1;
      display: flex;
      justify-content: flex-end;
      gap: 8px;
    }
    .auth-actions button {
      padding: 10px 14px;
      box-shadow: none;
    }
    .auth-actions .logout-button {
      color: var(--text);
      background: rgba(255, 255, 255, .14);
    }
    .stage-wrap {
      position: relative;
      height: clamp(360px, calc(100dvh - 210px), 620px);
      min-height: 360px;
      border: 1px solid rgba(255, 255, 255, .16);
      border-radius: 26px;
      overflow: hidden;
      background: rgba(8, 6, 20, .72);
      box-shadow: 0 28px 90px rgba(0, 0, 0, .42);
    }
    canvas {
      display: block;
      width: 100%;
      height: 100%;
      touch-action: manipulation;
    }
    .overlay {
      position: absolute;
      inset: 0;
      display: grid;
      place-items: center;
      padding: 20px;
      background: linear-gradient(180deg, rgba(15, 7, 22, .05), rgba(15, 7, 22, .72));
    }
    .card {
      width: min(560px, 100%);
      padding: 24px;
      border: 1px solid rgba(255, 255, 255, .18);
      border-radius: 24px;
      background: rgba(22, 10, 31, .86);
      box-shadow: 0 20px 70px rgba(0, 0, 0, .35);
      text-align: center;
      backdrop-filter: blur(16px);
    }
    .card h2 {
      margin: 0 0 10px;
      font-size: clamp(28px, 5vw, 46px);
    }
    .card p {
      margin: 10px 0;
      color: var(--muted);
      font-weight: 700;
      line-height: 1.45;
    }
    .actions {
      display: flex;
      justify-content: center;
      flex-wrap: wrap;
      gap: 10px;
      margin-top: 18px;
    }
    button {
      border: 0;
      border-radius: 999px;
      padding: 13px 20px;
      color: #1f0911;
      background: var(--gold);
      font: inherit;
      font-weight: 900;
      cursor: pointer;
      box-shadow: 0 12px 28px rgba(255, 209, 102, .25);
      transition: transform .14s ease, filter .14s ease;
    }
    button:hover { transform: translateY(-1px); filter: brightness(1.05); }
    button.secondary {
      color: var(--text);
      background: rgba(255, 255, 255, .14);
      box-shadow: none;
    }
    button:disabled {
      cursor: not-allowed;
      opacity: .6;
      transform: none;
    }
    .hint {
      color: var(--muted);
      font-size: 14px;
      font-weight: 800;
    }
    .hidden { display: none; }
    @media (max-width: 720px) {
      body { overflow: auto; }
      .shell { padding: 14px; min-height: 100svh; }
      header { align-items: flex-start; flex-direction: column; }
      .top-status { width: 100%; }
      .scoreboard { min-width: 118px; padding: 10px 12px; }
      .stage-wrap {
        height: min(62svh, 520px);
        min-height: 360px;
        border-radius: 20px;
      }
      footer { align-items: flex-start; flex-direction: column; }
    }
    @media (max-height: 680px) {
      h1 { font-size: clamp(30px, 5.5vw, 54px); }
      .subtitle { margin-top: 4px; }
      .stage-wrap {
        height: 430px;
        min-height: 340px;
      }
      .card { padding: 18px; }
    }
  </style>
</head>
<body>
  <main class="shell">
    <header>
      <div>
        <h1>Flappy Demon</h1>
        <p class="subtitle">Pule. Sobreviva. Cada obstaculo vale 1 moeda.</p>
      </div>
      <div class="top-status">
        <div class="scoreboard" aria-live="polite">
          <span>Obstaculos</span>
          <strong id="score">0</strong>
        </div>
        <div class="status-pill" id="botStatusCard" data-state="offline" aria-live="polite">
          <span>Status do bot</span>
          <strong id="botStatusText">Verificando...</strong>
        </div>
        <div class="status-pill" id="authStatusCard" data-state="guest" aria-live="polite">
          <span>Discord</span>
          <strong id="authStatusText">Verificando login...</strong>
        </div>
        <div class="auth-actions">
          <button id="loginBtn" type="button">Entrar com Discord</button>
          <button id="logoutBtn" type="button" class="logout-button hidden">Sair</button>
        </div>
      </div>
    </header>
    <section class="stage-wrap" id="stageWrap">
      <canvas id="game" width="960" height="540"></canvas>
      <div class="overlay" id="overlay">
        <div class="card">
          <h2 id="overlayTitle">Pronto?</h2>
          <p id="overlayText">Use espaco, clique ou toque para pular. O jogo ficou fora da embed porque aqui da para controlar em tempo real.</p>
          <div class="actions">
            <button id="startBtn" type="button">Comecar</button>
            <button id="claimBtn" type="button" class="hidden">Resgatar moedas</button>
            <button id="againBtn" type="button" class="secondary hidden">Jogar de novo</button>
          </div>
        </div>
      </div>
    </section>
    <footer>
      <div class="hint">Dica: no celular, toque em qualquer lugar da tela do jogo.</div>
      <div class="hint" id="claimStatus">Abra pelo comando d_flappy para receber moedas.</div>
    </footer>
  </main>
  <script>
    const params = new URLSearchParams(window.location.search);
    const token = params.get("token") || "";
    const tokenPayload = decodeGameToken(token);
    const canvas = document.getElementById("game");
    const ctx = canvas.getContext("2d");
    const stageWrap = document.getElementById("stageWrap");
    const scoreEl = document.getElementById("score");
    const overlay = document.getElementById("overlay");
    const overlayTitle = document.getElementById("overlayTitle");
    const overlayText = document.getElementById("overlayText");
    const startBtn = document.getElementById("startBtn");
    const claimBtn = document.getElementById("claimBtn");
    const againBtn = document.getElementById("againBtn");
    const claimStatus = document.getElementById("claimStatus");
    const botStatusCard = document.getElementById("botStatusCard");
    const botStatusText = document.getElementById("botStatusText");
    const authStatusCard = document.getElementById("authStatusCard");
    const authStatusText = document.getElementById("authStatusText");
    const loginBtn = document.getElementById("loginBtn");
    const logoutBtn = document.getElementById("logoutBtn");
    const DASHBOARD_SESSION_STORAGE_KEY = "discord_bot_dashboard_session";
    let authState = { authenticated: false, user: null };

    const world = { width: 960, height: 540 };
    const spriteUrls = Array.from({ length: 8 }, (_, index) => `/static/games/flappy/diablo_fly_${index}.png`);
    const spriteFrames = [];
    let spritesReady = false;
    let bird, pipes, score, running, ended, lastFrame, spawnTimer, groundOffset, claimed, spriteFrameIndex, animationTimer;

    function resize() {
      const rect = stageWrap.getBoundingClientRect();
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.floor(rect.width * ratio);
      canvas.height = Math.floor(rect.height * ratio);
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      world.width = rect.width;
      world.height = rect.height;
      draw();
    }

    function reset() {
      bird = { x: world.width * 0.23, y: world.height * 0.45, radius: 23, velocity: 0 };
      pipes = [];
      score = 0;
      running = false;
      ended = false;
      claimed = false;
      lastFrame = 0;
      spawnTimer = 0;
      groundOffset = 0;
      spriteFrameIndex = 0;
      animationTimer = 0;
      scoreEl.textContent = "0";
      claimStatus.textContent = token
        ? (tokenIsExpired()
          ? "Sessao expirada. Use d_flappy novamente para gerar um novo link."
          : (authState.authenticated ? "Recompensa pronta para resgate ao fim da partida." : "Entre com Discord para resgatar moedas ao fim da partida."))
        : "Sessao sem token: abra pelo d_flappy para receber moedas.";
      startBtn.classList.remove("hidden");
      claimBtn.classList.add("hidden");
      againBtn.classList.add("hidden");
      claimBtn.disabled = false;
      overlayTitle.textContent = "Pronto?";
      overlayText.textContent = "Use espaco, clique ou toque para pular. Passe pelos portais e acumule moedas.";
      overlay.classList.remove("hidden");
      draw();
    }

    function start() {
      running = true;
      ended = false;
      overlay.classList.add("hidden");
      flap();
      requestAnimationFrame(loop);
    }

    function flap() {
      if (ended) return;
      if (!running) {
        start();
        return;
      }
      bird.velocity = -470;
    }

    function spawnPipe() {
      const gap = Math.max(150, Math.min(220, world.height * 0.32));
      const margin = 70;
      const center = margin + gap / 2 + Math.random() * (world.height - margin * 2 - gap);
      pipes.push({
        x: world.width + 40,
        width: 76,
        gapTop: center - gap / 2,
        gapBottom: center + gap / 2,
        scored: false,
      });
    }

    function loop(timestamp) {
      if (!running) return;
      if (!lastFrame) lastFrame = timestamp;
      const dt = Math.min((timestamp - lastFrame) / 1000, 0.034);
      lastFrame = timestamp;
      update(dt);
      draw();
      if (running) requestAnimationFrame(loop);
    }

    function update(dt) {
      const speed = 245 + Math.min(score * 5, 90);
      bird.velocity += 1350 * dt;
      bird.y += bird.velocity * dt;
      animationTimer += dt;
      if (animationTimer >= 0.075) {
        spriteFrameIndex = (spriteFrameIndex + 1) % Math.max(spriteFrames.length, 1);
        animationTimer = 0;
      }
      spawnTimer -= dt;
      groundOffset = (groundOffset + speed * dt) % 48;
      if (spawnTimer <= 0) {
        spawnPipe();
        spawnTimer = 1.34;
      }
      for (const pipe of pipes) {
        pipe.x -= speed * dt;
        if (!pipe.scored && pipe.x + pipe.width < bird.x) {
          pipe.scored = true;
          score += 1;
          scoreEl.textContent = String(score);
        }
      }
      pipes = pipes.filter(pipe => pipe.x + pipe.width > -50);
      if (bird.y - bird.radius < 0 || bird.y + bird.radius > world.height) {
        return finish("O demoniozinho bateu no limite da tela.");
      }
      for (const pipe of pipes) {
        const insideX = bird.x + bird.radius > pipe.x && bird.x - bird.radius < pipe.x + pipe.width;
        const outsideGap = bird.y - bird.radius < pipe.gapTop || bird.y + bird.radius > pipe.gapBottom;
        if (insideX && outsideGap) {
          return finish("Bateu no portal. Drama, tragedia e uma pena carbonizada.");
        }
      }
    }

    function draw() {
      if (!ctx) return;
      ctx.clearRect(0, 0, world.width, world.height);
      const gradient = ctx.createLinearGradient(0, 0, 0, world.height);
      gradient.addColorStop(0, "#26113b");
      gradient.addColorStop(.58, "#4b1631");
      gradient.addColorStop(1, "#160915");
      ctx.fillStyle = gradient;
      ctx.fillRect(0, 0, world.width, world.height);
      drawStars();
      if (!bird) return;
      drawPipes();
      drawBird();
      drawGround();
    }

    function drawStars() {
      ctx.fillStyle = "rgba(255, 209, 102, .55)";
      for (let i = 0; i < 38; i++) {
        const x = (i * 97 + groundOffset * .25) % world.width;
        const y = (i * 53) % Math.max(80, world.height * .65);
        const radius = (i % 3) + 1;
        ctx.beginPath();
        ctx.arc(x, y, radius, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    function drawPipes() {
      for (const pipe of pipes) {
        const grd = ctx.createLinearGradient(pipe.x, 0, pipe.x + pipe.width, 0);
        grd.addColorStop(0, "#0f8f74");
        grd.addColorStop(.5, "#28e0ad");
        grd.addColorStop(1, "#0b6f5b");
        ctx.fillStyle = grd;
        roundRect(pipe.x, -20, pipe.width, pipe.gapTop + 20, 16);
        roundRect(pipe.x, pipe.gapBottom, pipe.width, world.height - pipe.gapBottom + 20, 16);
        ctx.fillStyle = "rgba(255,255,255,.2)";
        ctx.fillRect(pipe.x + 12, 0, 8, pipe.gapTop);
        ctx.fillRect(pipe.x + 12, pipe.gapBottom, 8, world.height - pipe.gapBottom);
      }
    }

    function drawBird() {
      ctx.save();
      ctx.translate(bird.x, bird.y);
      ctx.rotate(Math.max(-0.45, Math.min(0.65, bird.velocity / 700)));
      if (spritesReady && spriteFrames.length > 0) {
        const frame = spriteFrames[spriteFrameIndex % spriteFrames.length];
        const drawSize = Math.min(132, Math.max(98, world.height * 0.2));
        ctx.drawImage(frame, -drawSize / 2, -drawSize / 2, drawSize, drawSize);
      } else {
        ctx.fillStyle = "#ff4d4d";
        ctx.beginPath();
        ctx.arc(0, 0, bird.radius, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    function loadSprites() {
      let loaded = 0;
      for (const url of spriteUrls) {
        const image = new Image();
        image.onload = () => {
          loaded += 1;
          if (loaded === spriteUrls.length) {
            spritesReady = true;
            draw();
          }
        };
        image.src = url;
        spriteFrames.push(image);
      }
    }

    function drawGround() {
      ctx.fillStyle = "rgba(15, 7, 22, .72)";
      ctx.fillRect(0, world.height - 20, world.width, 20);
      ctx.strokeStyle = "rgba(255, 209, 102, .35)";
      ctx.lineWidth = 3;
      ctx.beginPath();
      for (let x = -groundOffset; x < world.width + 48; x += 48) {
        ctx.moveTo(x, world.height - 20);
        ctx.lineTo(x + 24, world.height - 8);
        ctx.lineTo(x + 48, world.height - 20);
      }
      ctx.stroke();
    }

    function roundRect(x, y, w, h, r) {
      const radius = Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2);
      ctx.beginPath();
      ctx.moveTo(x + radius, y);
      ctx.arcTo(x + w, y, x + w, y + h, radius);
      ctx.arcTo(x + w, y + h, x, y + h, radius);
      ctx.arcTo(x, y + h, x, y, radius);
      ctx.arcTo(x, y, x + w, y, radius);
      ctx.closePath();
      ctx.fill();
    }

    function finish(reason) {
      running = false;
      ended = true;
      overlayTitle.textContent = "Fim de jogo";
      overlayText.textContent = `${reason} Pontuacao: ${score}.`;
      startBtn.classList.add("hidden");
      againBtn.classList.remove("hidden");
      if (token) {
        claimBtn.classList.remove("hidden");
      }
      overlay.classList.remove("hidden");
    }

    async function claimReward() {
      if (!token || claimed) return;
      if (tokenIsExpired()) {
        claimStatus.textContent = "Sessao expirada. Use d_flappy novamente para gerar um novo link.";
        overlayText.textContent = "Esse link de partida expirou. Volte ao Discord e use d_flappy para criar uma nova sessao.";
        claimBtn.disabled = true;
        return;
      }
      if (!authState.authenticated) {
        claimStatus.textContent = "Entre com Discord antes de resgatar as moedas.";
        startLogin();
        return;
      }
      claimed = true;
      claimBtn.disabled = true;
      claimStatus.textContent = "Resgatando moedas...";
      try {
        const response = await fetch("/api/games/flappy/claim", {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ token, score }),
          credentials: "include",
        });
        const data = await response.json();
        if (!response.ok) {
          if (response.status === 401 && data.detail === "Invalid game session.") {
            throw new Error("Sessao expirada. Use d_flappy novamente para gerar um novo link.");
          }
          if (response.status === 401 && data.detail === "Discord login required.") {
            authState = { authenticated: false, user: null };
            renderAuthState();
            throw new Error("Entre com Discord antes de resgatar as moedas.");
          }
          throw new Error(data.detail || "Falha ao resgatar.");
        }
        const prefix = data.already_claimed ? "Essa partida ja tinha sido resgatada." : `+${data.reward} moeda(s)!`;
        claimStatus.textContent = `${prefix} Saldo atual: ${data.balance_text}.`;
        overlayText.textContent = `${prefix} Saldo atual: ${data.balance_text}.`;
      } catch (error) {
        claimed = false;
        claimBtn.disabled = false;
        claimStatus.textContent = error.message || "Nao consegui resgatar agora.";
      }
    }

    function decodeGameToken(value) {
      if (!value || !value.includes(".")) return null;
      try {
        const body = value.split(".", 1)[0];
        const normalized = body.replace(/-/g, "+").replace(/_/g, "/");
        const padded = normalized + "=".repeat((4 - normalized.length % 4) % 4);
        return JSON.parse(atob(padded));
      } catch {
        return null;
      }
    }

    function tokenIsExpired() {
      return Boolean(tokenPayload && tokenPayload.exp && Date.now() / 1000 > Number(tokenPayload.exp));
    }

    function getDashboardSessionKey() {
      return window.localStorage.getItem(DASHBOARD_SESSION_STORAGE_KEY);
    }

    function setDashboardSessionKey(sessionKey) {
      if (sessionKey) {
        window.localStorage.setItem(DASHBOARD_SESSION_STORAGE_KEY, sessionKey);
        return;
      }
      window.localStorage.removeItem(DASHBOARD_SESSION_STORAGE_KEY);
    }

    function authHeaders(extraHeaders = {}) {
      const sessionKey = getDashboardSessionKey();
      return {
        ...extraHeaders,
        ...(sessionKey ? { "X-Dashboard-Session": sessionKey } : {}),
      };
    }

    function currentReturnPath() {
      const url = new URL(window.location.href);
      url.searchParams.delete("auth_ticket");
      url.searchParams.delete("auth_error");
      url.searchParams.delete("auth_error_description");
      return `${url.pathname}${url.search}`;
    }

    function startLogin() {
      const loginUrl = new URL("/auth/discord/login", window.location.origin);
      loginUrl.searchParams.set("return_to", currentReturnPath());
      window.location.assign(loginUrl.toString());
    }

    async function logout() {
      await fetch("/auth/logout", {
        credentials: "include",
        headers: authHeaders(),
        method: "POST",
      }).catch(() => null);
      setDashboardSessionKey(null);
      authState = { authenticated: false, user: null };
      renderAuthState();
    }

    async function completeDiscordLogin(ticket) {
      const response = await fetch("/auth/complete", {
        body: JSON.stringify({ ticket }),
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        method: "POST",
      });
      if (!response.ok) throw new Error("Nao consegui completar o login Discord.");
      const data = await response.json();
      setDashboardSessionKey(data.dashboard_session_key);
      return data;
    }

    async function getCurrentUser() {
      const response = await fetch("/auth/me", {
        credentials: "include",
        headers: authHeaders(),
      });
      if (!response.ok) {
        setDashboardSessionKey(null);
        return { authenticated: false, user: null };
      }
      const data = await response.json();
      setDashboardSessionKey(data.dashboard_session_key);
      return data;
    }

    async function refreshBotStatus() {
      try {
        const response = await fetch("/bot/status", { credentials: "include" });
        if (!response.ok) throw new Error("status failed");
        const data = await response.json();
        botStatusCard.dataset.state = data.status;
        botStatusText.textContent = data.status === "online" ? "Online" : "Offline";
      } catch {
        botStatusCard.dataset.state = "offline";
        botStatusText.textContent = "Indisponivel";
      }
    }

    async function refreshAuth() {
      const params = new URLSearchParams(window.location.search);
      const authTicket = params.get("auth_ticket");
      const authError = params.get("auth_error");

      try {
        if (authError) {
          authStatusText.textContent = `Falha no login: ${authError}`;
          authStatusCard.dataset.state = "guest";
          params.delete("auth_error");
          params.delete("auth_error_description");
          window.history.replaceState({}, document.title, `${window.location.pathname}?${params.toString()}`);
          return;
        }

        authState = authTicket ? await completeDiscordLogin(authTicket) : await getCurrentUser();
        if (authTicket) {
          params.delete("auth_ticket");
          const nextSearch = params.toString();
          window.history.replaceState(
            {},
            document.title,
            `${window.location.pathname}${nextSearch ? `?${nextSearch}` : ""}`,
          );
        }
      } catch (error) {
        authState = { authenticated: false, user: null };
        authStatusText.textContent = error.message || "Falha ao verificar login.";
      }

      renderAuthState();
    }

    function renderAuthState() {
      if (authState.authenticated && authState.user) {
        const username = authState.user.global_name || authState.user.username || "Discord";
        authStatusCard.dataset.state = "authenticated";
        authStatusText.textContent = `Logado como ${username}`;
        loginBtn.classList.add("hidden");
        logoutBtn.classList.remove("hidden");
        if (token) {
          claimStatus.textContent = tokenIsExpired()
            ? "Sessao expirada. Use d_flappy novamente para gerar um novo link."
            : "Login validado. Jogue e resgate as moedas ao final.";
        }
        return;
      }

      authStatusCard.dataset.state = "guest";
      authStatusText.textContent = "Login necessario para resgate";
      loginBtn.classList.remove("hidden");
      logoutBtn.classList.add("hidden");
      if (token) {
        claimStatus.textContent = tokenIsExpired()
          ? "Sessao expirada. Use d_flappy novamente para gerar um novo link."
          : "Entre com Discord para resgatar moedas ao fim da partida.";
      }
    }

    startBtn.addEventListener("click", start);
    againBtn.addEventListener("click", reset);
    claimBtn.addEventListener("click", claimReward);
    loginBtn.addEventListener("click", startLogin);
    logoutBtn.addEventListener("click", () => void logout());
    window.addEventListener("keydown", event => {
      if (event.code === "Space" || event.code === "ArrowUp") {
        event.preventDefault();
        flap();
      }
    });
    canvas.addEventListener("pointerdown", event => {
      event.preventDefault();
      flap();
    });
    window.addEventListener("resize", resize);
    loadSprites();
    resize();
    reset();
    void refreshBotStatus();
    void refreshAuth();
  </script>
</body>
</html>"""
