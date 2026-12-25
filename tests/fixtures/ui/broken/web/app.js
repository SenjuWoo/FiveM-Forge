const app = document.getElementById('app');
const post = (name, host = GetParentResourceName()) => fetch(`https://${host}/${name}`, { method: 'POST', body: '{}' });
window.addEventListener('message', ({ data }) => {
  app.classList.toggle('on', data.action === 'open');
  if (data.action === 'open') setInterval(() => { document.getElementById('tiny').textContent = 'Nobody can read this ' + Date.now(); }, 50);
});
for (const [id, name, host] of [['bad', 'nobody'], ['quiet', 'silent'], ['lost', 'forgets'], ['other', 'x', 'elsewhere']]) document.getElementById(id).onclick = () => post(name, host);
console.error('something went wrong');
undefinedFunction();
