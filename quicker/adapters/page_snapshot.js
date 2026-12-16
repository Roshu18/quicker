(() => {
  const INTERACTIVE_SELECTOR = 'a[href],button,input,select,textarea,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=checkbox],[role=option],[contenteditable=true],h1,h2,h3';
  const MAX_ELEMENTS = 250;
  const MAX_NAME_LENGTH = 60;
  // Page-local identity without modifying site attributes or trusting cloned ids.
  const state = window.__quickerState ??= {
    document: String(performance.timeOrigin) + '-' + Math.random().toString(36).slice(2),
    ids: new WeakMap(), nodes: new Map(), next: 1
  };
  const current = new Map();
  window.__quickerFind = id => {
    const item = state.nodes.get(id);
    if (!item || !item.node.isConnected || !isVisible(item.node)) return null;
    if (item.name !== nameOf(item.node) || item.role !== roleOf(item.node)) return null;
    return item.node;
  };
  window.__quickerBegin = () => {
    state.observer?.disconnect();
    state.changed = 0;
    state.observer = new MutationObserver(() => state.changed = performance.now());
    state.observer.observe(document, {subtree:true,childList:true,attributes:true,characterData:true});
    clearTimeout(state.cleanup);
    state.cleanup = setTimeout(() => state.observer.disconnect(), 3000);
  };
  // block 'center' is the retry: it clears sticky headers that cover an element scrolled to an edge.
  window.__quickerCenter = (id, block = 'nearest') => {
    const element = window.__quickerFind(id);
    if (!element || document.hidden || element.matches(':disabled') ||
        element.closest('[inert],[aria-disabled="true"]')) return null;
    element.scrollIntoView({block,inline:'nearest',behavior:'instant'});
    const box = element.getBoundingClientRect();
    const x = (Math.max(0,box.left)+Math.min(innerWidth,box.right))/2;
    const y = (Math.max(0,box.top)+Math.min(innerHeight,box.bottom))/2;
    const hit = document.elementFromPoint(x,y);
    if (!hit || !element.contains(hit)) return null;
    window.__quickerBegin();
    return [x,y];
  };
  window.__quickerClear = (id, block) => {
    const element = window.__quickerFind(id);
    if (!element || element.readOnly || !(element.matches('textarea,input') || element.isContentEditable)
        || !window.__quickerCenter(id, block)) return false;
    element.focus({preventScroll:true});
    if (document.activeElement !== element) return false;
    if (element.isContentEditable) {
      const range = document.createRange();
      range.selectNodeContents(element);
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    } else {
      if (element.matches('input') && !['text','search','tel','url','email','password','number'].includes(element.type))
        return false;
      element.select();
    }
    return element.isConnected && document.activeElement === element;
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
    element.getAttribute('aria-label') || element.labels?.[0]?.innerText ||
    (element.matches('input[type=submit],input[type=button]') ? element.value : '') ||
    (element.isContentEditable ? '' : element.innerText) || element.placeholder ||
    element.title || element.alt || element.querySelector?.('img[alt]')?.alt || element.name || ''
  );
  const describe = (element) => {
    const role = roleOf(element);
    const parts = [role, nameOf(element)];
    if (element.type !== 'password' && 'value' in element && element.value && !['btn', 'checkbox', 'radio'].includes(role)) parts.push('=' + shorten(element.value));
    if (element.checked) parts.push('[x]');
    if (element.disabled) parts.push('[off]');
    return parts.filter(Boolean).join(' ');
  };

  const rows = [];
  for (const element of document.querySelectorAll(INTERACTIVE_SELECTOR)) {
    if (rows.length >= MAX_ELEMENTS) break;
    if (!isVisible(element)) continue;
    if (!state.ids.has(element)) state.ids.set(element, state.document + ':' + state.next++);
    const id = state.ids.get(element);
    current.set(id, {node:element, name:nameOf(element), role:roleOf(element)});
    rows.push([id, describe(element)]);
  }
  state.nodes = current;
  return { document: state.document, title: document.title, rows };
})()
