const box = document.getElementById('box');
const post = (name, data = {}) => fetch(`https://${GetParentResourceName()}/${name}`, { method: 'POST', body: JSON.stringify(data) }).then(r => r.json());

window.addEventListener('message', ({ data }) => {
  if (data.action === 'open') box.hidden = false;
  if (data.action === 'close') box.hidden = true;
  if ('count' in data) document.getElementById('count').textContent = data.count;
});
document.getElementById('add').onclick = () => post('add', { by: 2 });
document.getElementById('close').onclick = () => post('close');
addEventListener('keydown', e => { if (e.key === 'Escape') post('close'); });
