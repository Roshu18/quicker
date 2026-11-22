(() => {
  const INTERACTIVE_SELECTOR = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=option],[contenteditable=true],h1,h2,h3';
  const MAX_ELEMENTS = 250;
  const MAX_NAME_LENGTH = 60;
  window.__quickerNextId = window.__quickerNextId || 1;

  window.__quickerFind = (id) => document.querySelector(`[data-q="${id}"]`);
  window.__quickerCenter = (id) => {
    const element = window.__quickerFind(id);
    if (!element) return null;
    element.scrollIntoView({ block: 'center', inline: 'center' });
    const box = element.getBoundingClientRect();
    const point = [box.left + box.width / 2, box.top + box.height / 2];
    const hit = document.elementFromPoint(point[0], point[1]);
    const canReceiveMouse = document.visibilityState === 'visible';
    if (canReceiveMouse && hit && (element.contains(hit) || hit.contains(element))) return point;
    element.click();
    return 'clicked';
  };
  window.__quickerClear = (id) => {
    const element = window.__quickerFind(id);
    if (!element) return false;
    element.scrollIntoView({ block: 'center' });
    element.focus();
    if ('select' in element) element.select();
    else document.execCommand('selectAll');
    return true;
  };

  const isVisible = (element) => {
    const box = element.getBoundingClientRect();
    if (box.width === 0 || box.height === 0) return false;
    const style = getComputedStyle(element);
    return style.visibility !== 'hidden' && style.display !== 'none';
  };
  const shorten = (text) => {
    const cleaned = (text || '').replace(/\s+/g, ' ').trim();
    return cleaned.length > MAX_NAME_LENGTH ? cleaned.slice(0, MAX_NAME_LENGTH - 1) + '…' : cleaned;
  };
  const roleOf = (element) => {
    const tag = element.tagName.toLowerCase();
    if (tag === 'a') return 'link';
    if (tag === 'input') return element.type === 'submit' || element.type === 'button' ? 'btn' : element.type === 'checkbox' || element.type === 'radio' ? element.type : 'input';
    if (/^h[1-3]$/.test(tag)) return tag;
    if (tag === 'textarea') return 'input';
    if (tag === 'button' || tag === 'summary') return 'btn';
    return element.getAttribute('role') || (element.isContentEditable ? 'input' : tag);
  };
  const nameOf = (element) => shorten(
    element.getAttribute('aria-label') || element.innerText || element.placeholder ||
    element.title || element.alt || element.querySelector?.('img[alt]')?.alt || element.name || ''
  );
  const describe = (element) => {
    const role = roleOf(element);
    const parts = [role, nameOf(element)];
    if ('value' in element && element.value && !['btn', 'checkbox', 'radio'].includes(role)) parts.push('=' + shorten(element.value));
    if (element.checked) parts.push('[x]');
    if (element.disabled) parts.push('[off]');
    return parts.filter(Boolean).join(' ');
  };

  const rows = [];
  for (const element of document.querySelectorAll(INTERACTIVE_SELECTOR)) {
    if (rows.length >= MAX_ELEMENTS) break;
    if (!isVisible(element)) continue;
    if (!element.dataset.q) element.dataset.q = String(window.__quickerNextId++);
    rows.push([element.dataset.q, describe(element)]);
  }
  return { document: String(performance.timeOrigin), title: document.title, rows };
})()
