const list = document.getElementById('offline-list');
const user = localStorage.getItem('kazi-user');

function saved() {
  return JSON.parse(localStorage.getItem('kazi-punches') || '[]');
}

function show() {
  list.replaceChildren(...saved().map(p => {
    const item = document.createElement('li');
    const time = new Date(p.at * 1000).toLocaleTimeString('en-KE', {hour: '2-digit', minute: '2-digit', hour12: false});
    item.textContent = `Check ${p.kind} saved at ${time}`;
    return item;
  }));
}

document.querySelectorAll('[data-punch]').forEach(button => button.addEventListener('click', () => {
  const punches = saved();
  punches.push({user, kind: button.dataset.punch, at: Math.floor(Date.now() / 1000)});
  localStorage.setItem('kazi-punches', JSON.stringify(punches));
  show();
}));

if (!user) {
  document.getElementById('offline-buttons').remove();
  document.getElementById('offline-help').textContent = 'Log in one time while you have a connection. After that, this phone can keep your check-in times when you are offline.';
}
show();
window.addEventListener('online', () => location.assign('/login'));
