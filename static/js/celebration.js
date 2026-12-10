/* Canvas confetti engine, stage/topic celebration modals, and English topic voice */

window.CourseCelebration = (function () {
  const ENGLISH_VOICE_LINES = [
    "YES! You're perfect. That's cool!",
    "YES! Awesome job! You nailed it!",
  ];
  const AUDIO_SRC = '/static/audio/topic_complete.mp3';

  function playVictoryChime() {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      const ctx = new AudioCtx();
      const notes = [523.25, 659.25, 783.99, 1046.5];
      notes.forEach((freq, idx) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(freq, ctx.currentTime + idx * 0.09);
        gain.gain.setValueAtTime(0.001, ctx.currentTime + idx * 0.09);
        gain.gain.exponentialRampToValueAtTime(0.16, ctx.currentTime + idx * 0.09 + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + idx * 0.09 + 0.35);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(ctx.currentTime + idx * 0.09);
        osc.stop(ctx.currentTime + idx * 0.09 + 0.36);
      });
    } catch (_err) {
      // AudioContext blocked or unavailable
    }
  }

  function launchConfetti(waves = 1) {
    const canvas = document.getElementById('confetti-canvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;

    const colors = ['#4f46e5', '#059669', '#f59e0b', '#ec4899', '#06b6d4', '#8b5cf6'];
    const particles = [];

    function spawnWave(count) {
      for (let i = 0; i < count; i++) {
        particles.push({
          x: Math.random() * canvas.width,
          y: -10 - Math.random() * 120,
          w: 7 + Math.random() * 6,
          h: 4 + Math.random() * 5,
          vx: (Math.random() - 0.5) * 5,
          vy: 2.5 + Math.random() * 4.5,
          rot: Math.random() * Math.PI * 2,
          vrot: (Math.random() - 0.5) * 0.2,
          color: colors[Math.floor(Math.random() * colors.length)],
        });
      }
    }

    spawnWave(waves > 1 ? 140 : 90);
    if (waves > 1) {
      setTimeout(() => spawnWave(110), 450);
    }

    let animId = null;
    const startTime = performance.now();

    function tick(now) {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      for (let i = particles.length - 1; i >= 0; i--) {
        const p = particles[i];
        p.x += p.vx;
        p.y += p.vy;
        p.vy += 0.05;
        p.rot += p.vrot;
        if (p.y > canvas.height + 30) {
          particles.splice(i, 1);
          continue;
        }
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.color;
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
        ctx.restore();
      }
      if (particles.length > 0 && now - startTime < 4200) {
        animId = requestAnimationFrame(tick);
      } else {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        if (animId) cancelAnimationFrame(animId);
      }
    }

    requestAnimationFrame(tick);
  }

  function speakFallback() {
    playVictoryChime();
    if (!('speechSynthesis' in window)) return;
    try {
      window.speechSynthesis.cancel();
      const line = ENGLISH_VOICE_LINES[0];
      const utterance = new SpeechSynthesisUtterance(line);
      utterance.lang = 'en-US';
      utterance.rate = 1.03;
      utterance.pitch = 1.14;
      utterance.volume = 1.0;
      const voices = window.speechSynthesis.getVoices ? window.speechSynthesis.getVoices() : [];
      const preferred = voices.find(
        (v) =>
          v.lang &&
          v.lang.toLowerCase().startsWith('en') &&
          /aria|jenny|natural|google|samantha|zira/i.test(v.name)
      );
      if (preferred) {
        utterance.voice = preferred;
      }
      window.speechSynthesis.speak(utterance);
    } catch (_err) {
      // Speech synthesis unavailable in current environment
    }
  }

  function playTopicCompleteVoice() {
    try {
      const audio = new Audio(AUDIO_SRC);
      audio.addEventListener('error', () => speakFallback(), { once: true });
      const playPromise = audio.play();
      if (playPromise && typeof playPromise.catch === 'function') {
        playPromise.catch(() => speakFallback());
      }
    } catch (_err) {
      speakFallback();
    }
  }

  function openModal({ icon, title, message, nextUrl, nextLabel, notice, isTopicComplete }) {
    const backdrop = document.getElementById('celebration-backdrop');
    if (!backdrop) return;

    document.getElementById('celebration-icon').textContent = icon || '🎉';
    document.getElementById('celebration-title').textContent = title || '';
    document.getElementById('celebration-message').textContent = message || '';

    const noticeEl = document.getElementById('celebration-notice');
    if (noticeEl) {
      if (notice) {
        noticeEl.textContent = notice;
        noticeEl.style.display = 'block';
      } else {
        noticeEl.style.display = 'none';
      }
    }

    const nextBtn = document.getElementById('celebration-next-btn');
    if (nextBtn) {
      if (nextUrl) {
        nextBtn.href = nextUrl;
        nextBtn.textContent = nextLabel || 'Continue';
        nextBtn.style.display = 'inline-flex';
      } else {
        nextBtn.style.display = 'none';
      }
    }

    const replayBtn = document.getElementById('celebration-replay-voice');
    if (replayBtn) {
      replayBtn.style.display = isTopicComplete ? 'inline-flex' : 'none';
    }

    backdrop.classList.add('is-open');
    launchConfetti(isTopicComplete ? 2 : 1);
    if (isTopicComplete) {
      playTopicCompleteVoice();
    }
  }

  function closeModal() {
    const backdrop = document.getElementById('celebration-backdrop');
    if (backdrop) backdrop.classList.remove('is-open');
  }

  document.addEventListener('DOMContentLoaded', () => {
    const closeBtn = document.getElementById('celebration-close-btn');
    const replayBtn = document.getElementById('celebration-replay-voice');
    const backdrop = document.getElementById('celebration-backdrop');
    if (closeBtn) closeBtn.addEventListener('click', closeModal);
    if (replayBtn) replayBtn.addEventListener('click', playTopicCompleteVoice);
    if (backdrop) {
      backdrop.addEventListener('click', (e) => {
        if (e.target === backdrop) closeModal();
      });
    }
  });

  return {
    showStageCelebration: ({ title, message, nextUrl, nextLabel }) =>
      openModal({
        icon: '🚀',
        title,
        message,
        nextUrl,
        nextLabel,
        isTopicComplete: false,
      }),
    showTopicCelebration: ({ title, message, nextUrl, nextLabel, notice }) =>
      openModal({
        icon: '🏆',
        title,
        message,
        nextUrl,
        nextLabel,
        notice,
        isTopicComplete: true,
      }),
    playTopicCompleteVoice,
  };
})();
