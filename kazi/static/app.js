// running clocks
const loadedAt = Date.now();

function tick() {
  document.querySelectorAll('[data-clock][data-running]').forEach(el => {
    const total = Number(el.dataset.clock) + Math.floor((Date.now() - loadedAt) / 1000);
    const minutes = String(Math.floor(total / 60) % 60).padStart(2, '0');
    el.textContent = `${Math.floor(total / 3600)}h ${minutes}m`;
  });
}
setInterval(tick, 5000);

// dialogs, delegated because the board gets replaced
document.addEventListener('click', event => {
  const opener = event.target.closest('[data-open]');
  if (opener) {
    const dialog = document.getElementById(opener.dataset.open);
    if (opener.dataset.action) {
      dialog.querySelector('form').action = opener.dataset.action;
      dialog.querySelector('h2').textContent = opener.dataset.title;
      dialog.querySelector('[name=at]').value = opener.dataset.time;
      dialog.querySelector('[name=at]').max = opener.dataset.time || dialog.querySelector('[name=at]').max;
    }
    dialog.showModal();
  }
  if (event.target.closest('[data-close]')) event.target.closest('dialog').close();
});

document.addEventListener('submit', event => {
  const question = event.target.dataset.confirm;
  if (question && !confirm(question)) event.preventDefault();
});

// parts of a page that keep themselves current
document.querySelectorAll('[data-refresh]').forEach(part => {
  setInterval(async () => {
    if (document.hidden || part.contains(document.activeElement)) return;
    try {
      const reply = await fetch(part.dataset.refresh);
      if (reply.redirected) return location.reload();
      if (reply.ok) part.innerHTML = await reply.text();
    } catch {
      // offline for a moment, the next round will catch up
    }
  }, Number(part.dataset.every));
});

const wall = document.querySelector('[data-walltime]');
if (wall) {
  const tell = () => {
    wall.textContent = new Date().toLocaleTimeString('en-KE', {timeZone: 'Africa/Nairobi', hour: '2-digit', minute: '2-digit', hour12: false});
  };
  tell();
  setInterval(tell, 1000);
}

// employee pages: send anything saved offline, and watch for a roll call
const {user, csrf} = document.body.dataset;

async function sendSaved() {
  const punches = JSON.parse(localStorage.getItem('kazi-punches') || '[]');
  const mine = punches.filter(p => p.user === user);
  if (!mine.length) return;
  const reply = await fetch('/me/sync', {method: 'POST', body: new URLSearchParams({csrf, punches: JSON.stringify(mine)})});
  if (!reply.ok || reply.redirected) return;
  localStorage.setItem('kazi-punches', JSON.stringify(punches.filter(p => p.user !== user)));
  location.reload();
}

if (user) {
  localStorage.setItem('kazi-user', user);
  sendSaved().catch(() => {});
  setInterval(async () => {
    try {
      const {rollcall} = await (await fetch('/me/alert')).json();
      if (rollcall && !document.querySelector('.alarm')) location.assign('/me');
    } catch {
      // try again next time
    }
  }, 15000);
}

// browsers only allow this on https or on the computer itself
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js');
