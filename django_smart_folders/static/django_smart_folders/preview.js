window.SmartFolderPreview = (form, matches, {element, button}, {
  key = 'results',
  row = item => element('li', '', item.name),
  empty = 'No matches.',
  active = () => true,
} = {}) => {
  let previewTimer, previewRequest, lastPreview;
  function cancelPreview() {
    clearTimeout(previewTimer);
    previewRequest?.abort();
  }
  form.closest('dialog')?.addEventListener('close', cancelPreview, {once:true});
  return function schedulePreview(delay = 0, valid = true) {
    const serialized = valid ? form.elements.rules.value : '';
    if (serialized === lastPreview) return;
    lastPreview = serialized;
    cancelPreview();
    matches.replaceChildren();
    if (!serialized) return;
    previewTimer = setTimeout(() => {
      if (!active()) return;
      const controller = new AbortController();
      previewRequest = controller;
      const body = new FormData();
      for (const name of ['csrfmiddlewaretoken', 'folder_id', 'parent']) {
        if (form.elements[name]) body.set(name, form.elements[name].value);
      }
      body.set('rules', serialized);
      const status = element(matches.matches('ul, ol') ? 'li' : 'p');
      matches.append(status);
      const current = () => !controller.signal.aborted && active();
      async function load() {
        status.textContent = 'Loading…';
        try {
          // Bound automatic requests for sparse rules. Keep the cursor so
          // continuing a long preview or retrying an outage preserves its rows.
          for (let page = 0; page < 4; page++) {
            const response = await fetch(form.dataset.rulesUrl, {method:'POST', body, credentials:'same-origin', signal:controller.signal});
            if (!current()) return;
            if (!response.ok) {
              const error = await response.json().catch(() => ({}));
              if (!current()) return;
              status.textContent = error.error || `Preview unavailable (HTTP ${response.status}).`;
              if (response.status >= 500 || response.status === 429) status.append(' ', button('Retry', load));
              return;
            }
            const result = await response.json();
            if (!current()) return;
            status.before(...result[key].map(row));
            if (!result.next) {
              if (status.previousElementSibling) status.remove();
              else status.textContent = empty;
              return;
            }
            body.set('after', result.next);
          }
          status.replaceChildren(button('Continue preview', load));
        } catch (_) {
          if (current()) status.replaceChildren('Preview unavailable. ', button('Retry', load));
        }
      }
      load();
    }, delay);
  };
};
