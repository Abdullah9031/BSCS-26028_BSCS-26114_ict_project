(function () {
  'use strict';

  const style = document.createElement('style');
  style.textContent = `
    html, body {
      overflow-y: auto !important;
    }
    body {
      min-height: 100vh;
    }
    .modal-backdrop,
    .modal-bg,
    .ov {
      overflow-y: auto !important;
      -webkit-overflow-scrolling: touch;
    }
    .map-modal,
    .modal,
    .m-card,
    .ov-card {
      max-height: calc(100vh - 24px);
      overflow-y: auto;
      -webkit-overflow-scrolling: touch;
    }
    .modal-head,
    .m-head,
    .ov-head {
      position: sticky;
      top: 0;
      z-index: 5;
      background: inherit;
      padding-top: 2px;
      padding-bottom: 6px;
    }
    @media (max-width: 780px) {
      html, body {
        overflow-y: auto !important;
      }
      .top-bar,
      .bar,
      .hud-top {
        position: sticky !important;
        top: 0;
      }
      .map-modal,
      .modal,
      .m-card,
      .ov-card {
        max-height: calc(100vh - 16px);
      }
    }
    .uniform-saved-panel {
      position: fixed;
      right: 12px;
      bottom: 76px;
      z-index: 24;
      width: 214px;
      padding: 10px;
      border-radius: 10px;
      background: rgba(15,23,42,.88);
      border: 1px solid rgba(148,163,184,.24);
      box-shadow: 0 8px 24px rgba(0,0,0,.28);
      color: #f8fafc;
      pointer-events: none;
    }
    .uniform-saved-panel.in-host {
      position: static;
      width: auto;
      margin-top: 8px;
      background: rgba(30,41,59,.72);
      box-shadow: none;
    }
    .uniform-saved-panel.drive-clear {
      display: none !important;
    }
    .uniform-saved-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      margin-bottom: 6px;
      font-size: 10px;
      font-weight: 700;
      letter-spacing: .06em;
      text-transform: uppercase;
      color: #94a3b8;
    }
    .uniform-saved-text {
      font-size: 11px;
      font-weight: 700;
      color: #34d399;
      text-align: right;
    }
    .uniform-saved-canvas {
      display: block;
      width: 100%;
      height: 72px;
      border-radius: 7px;
      background: rgba(30,41,59,.72);
    }
    @media (max-width: 680px) {
      .uniform-saved-panel { right: 8px; bottom: 124px; width: 180px; }
    }
  `;
  document.head.appendChild(style);

  const panel = document.createElement('aside');
  panel.className = 'uniform-saved-panel';
  panel.setAttribute('aria-label', 'Time saved comparison graph');
  panel.innerHTML = `
    <div class="uniform-saved-head">
      <span>Time Saved Graph</span>
      <span class="uniform-saved-text" id="uniform-saved-text">Waiting for race</span>
    </div>
    <canvas class="uniform-saved-canvas" id="uniform-saved-canvas" width="420" height="144"></canvas>
  `;
  const host = document.querySelector('.timer-panel, .timer, .race-box') || document.body;
  host.appendChild(panel);
  if (host !== document.body) panel.classList.add('in-host');

  const driveButtons = [
    'view-drive',
    'm-drive',
    'v-drive'
  ];
  const raceButtons = [
    'view-race',
    'm-race',
    'v-race'
  ];

  function setDrivingView(isDriving) {
    panel.classList.toggle('drive-clear', isDriving);
  }

  driveButtons.forEach(id => {
    document.getElementById(id)?.addEventListener('click', () => setDrivingView(true));
  });
  raceButtons.forEach(id => {
    document.getElementById(id)?.addEventListener('click', () => setDrivingView(false));
  });

  const canvas = panel.querySelector('#uniform-saved-canvas');
  const text = panel.querySelector('#uniform-saved-text');
  const ctx = canvas.getContext('2d');

  function parseSeconds(value) {
    if (!value) return null;
    const match = String(value).match(/(-?\d+(?:\.\d+)?)\s*s/i);
    return match ? Number(match[1]) : null;
  }

  function readPair() {
    const ids = [
      ['tf', 'ta', false],
      ['t-f', 't-a', false],
      ['t-fixed', 't-adapt', false],
      ['compare-fixed', 'compare-adaptive', true],
      ['compare-fixed', 'compare-coordinated', true]
    ];
    for (const [fixedId, adaptiveId, allowZero] of ids) {
      const fixed = parseSeconds(document.getElementById(fixedId)?.textContent);
      const adaptive = parseSeconds(document.getElementById(adaptiveId)?.textContent);
      if (fixed !== null && adaptive !== null && (allowZero || fixed > 0 || adaptive > 0)) return { fixed, adaptive };
    }
    return null;
  }

  function draw() {
    const pair = readPair();
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#1e293b';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    if (!pair) {
      text.textContent = 'Waiting for race';
      ctx.fillStyle = '#94a3b8';
      ctx.font = '700 24px sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('Start a race', canvas.width / 2, canvas.height / 2 + 8);
      return;
    }

    const max = Math.max(pair.fixed, pair.adaptive, 1);
    const chartTop = 30;
    const chartBottom = canvas.height - 34;
    const chartHeight = chartBottom - chartTop;
    const fixedHeight = chartHeight * pair.fixed / max;
    const adaptiveHeight = chartHeight * pair.adaptive / max;
    const barWidth = 90;
    const fixedX = 78;
    const adaptiveX = 252;

    ctx.fillStyle = '#f59e0b';
    ctx.fillRect(fixedX, chartBottom - fixedHeight, barWidth, fixedHeight);
    ctx.fillStyle = '#10b981';
    ctx.fillRect(adaptiveX, chartBottom - adaptiveHeight, barWidth, adaptiveHeight);
    ctx.fillStyle = '#e2e8f0';
    ctx.font = '700 22px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(`${pair.fixed.toFixed(1)}s`, fixedX + barWidth / 2, chartBottom - fixedHeight - 8);
    ctx.fillText(`${pair.adaptive.toFixed(1)}s`, adaptiveX + barWidth / 2, chartBottom - adaptiveHeight - 8);
    ctx.fillStyle = '#94a3b8';
    ctx.font = '700 18px sans-serif';
    ctx.fillText('FIXED', fixedX + barWidth / 2, canvas.height - 8);
    ctx.fillText('ADAPTIVE + EV', adaptiveX + barWidth / 2, canvas.height - 8);

    const saved = pair.fixed - pair.adaptive;
    text.textContent = Math.abs(saved) < 0.1
      ? 'Tie'
      : saved > 0
        ? `Adaptive saved ${saved.toFixed(1)}s`
        : `Fixed saved ${Math.abs(saved).toFixed(1)}s`;
  }

  setInterval(draw, 300);
  draw();

  document.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    document.querySelectorAll('.modal-backdrop.open, .modal-bg.open, .ov.open')
      .forEach(modal => modal.classList.remove('open'));
  });
})();
