'use strict';
{

  const el = id => document.getElementById(id);
  const fields = ['reference', 'draft'];
  const setText = (node, value) => { node.textContent = value; };
  const put = (id, value) => setText(el(id), value);
  const buttonText = (id, value) => setText(el(id).querySelector('span'), value);

  function language(lang, words) {
    document.documentElement.lang = lang;
    document.title = words.title;
    document.querySelectorAll('[data-i]').forEach(node => setText(node, words[node.dataset.i]));
    document.querySelectorAll('[data-label]').forEach(node => node.setAttribute('aria-label', words[node.dataset.label]));
    el('language').querySelector('span').lang = lang === 'en' ? 'zh-TW' : 'en';
    el('lab').href = lang === 'en' ? 'https://lslabs.tw/en/' : 'https://lslabs.tw/';
    el('reference').placeholder = words.sourcePlaceholder;
    el('draft').placeholder = words.draftPlaceholder;
  }

  function lineBreaks(text) {
    return text.replace(/\r\n?/g, '\n');
  }

  function span(input, passage) {
    if (!passage) return null;
    const value = lineBreaks(passage);
    const position = input.value.indexOf(value);
    if (position === -1) return null;
    return { start: position, end: position + value.length };
  }

  function align(field) {
    const area = el(field);
    const mirror = el(field + '-ink');
    mirror.style.width = area.clientWidth + 'px';
    mirror.scrollTop = area.scrollTop;
    mirror.scrollLeft = area.scrollLeft;
  }

  function mark(field, passage) {
    const area = el(field);
    const mirror = el(field + '-ink');
    const range = span(area, passage);
    mirror.replaceChildren();
    if (!range) return;
    const ink = document.createElement('mark');
    ink.textContent = area.value.slice(range.start, range.end);
    mirror.append(area.value.slice(0, range.start), ink, area.value.slice(range.end), '\u200b');
    align(field);
    const top = ink.offsetTop;
    if (top < area.scrollTop || top + ink.offsetHeight > area.scrollTop + area.clientHeight) {
      area.scrollTop = Math.max(0, top - 16);
    }
    align(field);
  }

  function clearMarks() {
    fields.forEach(field => el(field + '-ink').replaceChildren());
    for (const id of ['source-quote', 'draft-quote', 'message', 'advice']) put(id, '');
  }

  function focusDraft(excerpt) {
    const area = el('draft');
    const range = span(area, excerpt) ?? {start: area.value.length, end: area.value.length};
    area.focus();
    area.setSelectionRange(range.start, range.end);
    area.scrollIntoView({block: 'nearest'});
  }

  function showFinding(item, index, words) {
    const finding = item.findings[index];
    el('finding').hidden = !finding;
    if (!finding) {
      clearMarks();
      return;
    }
    put('severity', words[finding.level]);
    el('finding').dataset.level = finding.level;
    put('position', words.position(index + 1, item.findings.length));
    el('navigation').hidden = item.findings.length < 2;
    put('message', finding.message);
    put('advice', finding.advice);
    put('source-quote', finding.source || words.unavailable);
    put('draft-quote', finding.excerpt || words.unavailable);
    buttonText('locate', span(el('draft'), finding.excerpt) ? words.locate : words.editDraft);
    mark('reference', finding.source);
    mark('draft', finding.excerpt);
  }

  function renderReport(state, words) {
    const item = state.result?.items[state.index];
    el('report').hidden = !state.rows.length;
    el('report').dataset.status = item?.status ?? 'stale';
    el('exports').hidden = !item;
    el('finding').hidden = true;
    el('state-note').hidden = true;
    el('quotes').open = false;
    if (!item) {
      clearMarks();
      put('result-title', state.edited ? words.stale : words.empty);
      return;
    }
    const hasFindings = item.findings.length > 0;
    put('result-title', hasFindings ? words.counts(item.findings.length) : words[item.status]);
    if (!hasFindings) {
      put('state-note', item.status === 'clear' ? words.clearText : words.reviewCount);
      el('state-note').hidden = false;
    }
    showFinding(item, state.position, words);
  }

  function error(id, message) {
    put(id, message);
    el(id).hidden = !message;
  }

  function inputError(field, message) {
    error(field + '-error', message);
    el(field).setAttribute('aria-invalid', String(Boolean(message)));
  }

  function inputMessage(text, field, words) {
    if (!text.trim()) return field === 'draft' ? words.emptyDraft : words.emptySource;
    return text.length > 12000 ? words.tooLong : '';
  }

  function validate(rows, words) {
    for (const [index, row] of rows.entries()) {
      const errors = fields.map(field => inputMessage(row[field], field, words));
      const first = errors.findIndex(Boolean);
      if (first >= 0) return { index, errors, field: fields[first] };
    }
    return null;
  }

  function download(filename, text, type) {
    const url = URL.createObjectURL(new Blob([text], { type: type + ';charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 15000);
  }

  function tableCSV(rows) {
    const lines = ['sku,reference,draft'];
    for (const row of rows) {
      const cells = [row.sku, row.reference, row.draft];
      // Double quoting preserves CSV structure but does not prevent spreadsheet execution.
      if (cells.some(cell => /^[\s\p{Cf}\p{Cc}]*[=+@-]/u.test(cell.normalize('NFKC')))) {
        return {issue: 'unsafeCSV'};
      }
      lines.push(cells.map(value => '"' + value.replaceAll('"', '""') + '"').join(','));
    }
    const data = '\uFEFF' + lines.join('\r\n') + '\r\n';
    if (new TextEncoder().encode(data).byteLength > 2_000_000) return {issue: 'oversizeCSV'};
    return {data};
  }

  function nextIssue(state) {
    const items = state.result?.items;
    if (!items) return -1;
    for (let delta = 1; delta < items.length; delta++) {
      const index = (state.index + delta) % items.length;
      if (items[index].status !== 'clear') return index;
    }
    return -1;
  }

  function picker(state, words) {
    const select = el('sku');
    if (select.options.length !== state.rows.length) select.replaceChildren();
    state.rows.forEach(({sku}, index) => {
      const label = words[state.result?.items[index].status] ?? '';
      const option = select.options[index] ?? document.createElement('option');
      option.value = String(index);
      option.textContent = words.row(index + 1, sku, label);
      if (!option.parentNode) select.add(option);
    });
    select.value = String(state.index);
    el('next-sku').hidden = nextIssue(state) === -1;
    put('totals', state.result ? words.totals(state.result.summary) : words.stale);
  }

  function observeEditors() {
    const observer = new ResizeObserver(entries => entries.forEach(entry => align(entry.target.id)));
    for (const field of fields) {
      const area = el(field);
      observer.observe(area);
      area.addEventListener('scroll', () => align(field));
    }
  }

  globalThis.ProofReader = Object.freeze({
    el, fields, put, buttonText, language, clearMarks, focusDraft, showFinding, renderReport, error,
    inputError, validate, download, tableCSV, nextIssue, picker, observeEditors
  });
}
