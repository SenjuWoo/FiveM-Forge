// Puts text into the clipboard. The page has no focus, so the modern way (navigator.clipboard) is refused; a selected field works.
'use strict';

window.addEventListener('message', ({ data }) => {
  if (typeof data?.copy !== 'string') return;
  const field = document.createElement('textarea');
  field.value = data.copy;
  field.style.cssText = 'position:fixed;left:-9999px;top:0';
  document.body.append(field);
  field.select();
  document.execCommand('copy');
  field.remove();
});
