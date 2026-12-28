'use strict';
{
  const kit = globalThis.PageKit;
  const ui = globalThis.ProofReader;
  const {el, fields, put, error, buttonText} = ui;
  const on = (id, event, handler) => el(id).addEventListener(event, handler);
  const click = (id, handler) => on(id, 'click', handler);
  const modes = ['example', 'single', 'batch'];
  const tabs = new Map();
  let lang = 'en';
  let words = globalThis.ProofWords[lang];
  let mode = 'example';
  let pending;
  let reading = false;
  const current = () => tabs.get(mode);
  const product = () => current().rows[current().index];

  function tab(rows) {
    return {rows, index: 0, position: 0, edited: false, result: null, corrected: false};
  }

  function demo(corrected = false) {
    const {sku, reference, draft, revision} = kit.example(lang);
    const state = tab([{sku, reference, draft: corrected ? revision : draft}]);
    state.corrected = corrected;
    state.result = kit.review(state.rows, lang);
    tabs.set('example', state);
  }

  function labels() {
    const {corrected, edited, result} = current();
    const isDemo = mode === 'example';
    const isBatch = mode === 'batch';
    const preset = isDemo && !edited;
    el('source-note').hidden = !preset;
    el('manual-note').hidden = isBatch || preset;
    el('revision').hidden = !isDemo;
    el('revert').hidden = !isBatch || !modifiedRow();
    el('local-hint').hidden = isDemo || !el('revert').hidden;
    buttonText('revision', corrected || edited ? words.original : words.revision);
    buttonText('check', isBatch ? words.checkBatch : result ? words.recheck : words.check);
    put('source-meta', preset ? words.exampleMeta : '');
    put('draft-meta', preset ? (corrected ? words.correctedMeta : words.draftMeta) : '');
  }

  function modifiedRow() {
    const state = current();
    return Boolean(state.original && fields.some(field => product()[field] !== state.original[state.index][field]));
  }

  function render() {
    const state = current();
    const isBatch = mode === 'batch';
    el('imports').hidden = !isBatch;
    el('picker').hidden = !isBatch || !state.rows.length;
    el('sheet').hidden = !state.rows.length;
    if (isBatch) {
      buttonText('choose', state.rows.length ? words.chooseNew : words.choose);
      if (state.rows.length) ui.picker(state, words);
    }
    labels();
    for (const field of fields) {
      ui.inputError(field, '');
      el(field).value = product()?.[field] ?? '';
      el(field).scrollTop = 0;
    }
    error('result-error', '');
    ui.renderReport(state, words);
  }

  function changeMode(name, focus = false) {
    mode = name;
    for (const key of modes) {
      const node = el('mode-' + key);
      node.setAttribute('aria-selected', String(key === mode));
      node.tabIndex = key === mode ? 0 : -1;
    }
    el('workspace').setAttribute('aria-labelledby', 'mode-' + mode);
    if (focus) el('mode-' + mode).focus();
    render();
  }

  function navigate(event) {
    const index = modes.indexOf(mode);
    const targets = {
      ArrowRight: (index + 1) % modes.length,
      ArrowLeft: (index + modes.length - 1) % modes.length,
      Home: 0, End: modes.length - 1
    };
    if (!Object.hasOwn(targets, event.key)) return;
    event.preventDefault();
    changeMode(modes[targets[event.key]], true);
  }

  function edit(field) {
    const state = current();
    product()[field] = el(field).value;
    ui.inputError(field, '');
    error('result-error', '');
    if (state.edited && !state.result) {
      if (mode === 'batch') labels();
      return;
    }
    state.edited = true;
    state.result = null;
    state.position = 0;
    if (mode === 'batch') ui.picker(state, words);
    labels();
    ui.renderReport(state, words);
  }

  function move(step) {
    const state = current();
    const item = state.result.items[state.index];
    const count = item.findings.length;
    state.position = (state.position + step + count) % count;
    ui.showFinding(item, state.position, words);
  }

  function check() {
    const state = current();
    const issue = ui.validate(state.rows, words);
    if (issue) {
      state.index = issue.index;
      render();
      fields.forEach((field, index) => ui.inputError(field, issue.errors[index]));
      el(issue.field).focus();
      return;
    }
    state.position = 0;
    error('result-error', '');
    try {
      state.result = kit.review(state.rows, lang);
      if (mode === 'batch') ui.picker(state, words);
      labels();
      ui.renderReport(state, words);
      if (el('result-title').getBoundingClientRect().bottom > window.innerHeight) {
        el('report').scrollIntoView({block: 'nearest'});
      }
    } catch (ex) {
      state.result = null;
      ui.renderReport(state, words);
      error('result-error', words.badCheck + ' ' + ex.message);
    }
  }

  function switchLanguage() {
    lang = lang === 'en' ? 'zh-TW' : 'en';
    words = globalThis.ProofWords[lang];
    ui.language(lang, words);
    for (const [name, state] of tabs) {
      if (!state.result || (name === 'example' && !state.edited)) continue;
      state.result = kit.review(state.rows, lang);
      state.position = 0;
    }
    const sample = tabs.get('example');
    if (!sample.edited) demo(sample.corrected);
    error('batch-error', '');
    render();
  }

  function modal(section, title) {
    put('dialog-heading', title);
    for (const node of el('dialog').querySelectorAll('section')) node.hidden = node.id !== section;
    el('dialog').showModal();
  }

  function confirmChange(title, info, action, next) {
    pending = next;
    el('confirm').querySelector('p').textContent = info;
    put('replace', action);
    modal('confirm', title);
  }

  function changeExample() {
    const reload = () => {
      demo(!current().edited && !current().corrected);
      render();
    };
    if (current().edited) confirmChange(words.resetTitle, words.resetInfo, words.original, reload);
    else reload();
  }

  function newBatch(rows) {
    const state = tab(rows);
    state.original = rows.map(row => ({...row}));
    state.result = kit.review(rows, lang);
    tabs.set('batch', state);
    render();
  }

  function chooseProduct(index) {
    current().index = index;
    current().position = 0;
    render();
  }

  function restoreProduct() {
    const state = current();
    state.rows[state.index] = {...state.original[state.index]};
    state.result = null;
    state.position = 0;
    render();
    if (!ui.validate(state.rows, words)) check();
  }

  function importRows(text) {
    const rows = kit.parseCSV(text);
    if (current().rows.length) {
      confirmChange(words.replaceTitle, words.replaceInfo, words.replace, () => newBatch(rows));
    } else {
      newBatch(rows);
    }
  }

  function setReading(active) {
    reading = active;
    el('choose').disabled = reading;
    el('imports').setAttribute('aria-busy', String(active));
    const existing = tabs.get('batch').rows.length;
    buttonText('choose', active ? words.busy : existing ? words.chooseNew : words.choose);
  }

  async function readFile(files) {
    if (reading || !files.length) return;
    if (files.length !== 1) return error('batch-error', words.invalidCount);
    if (files[0].size > 2_000_000) return error('batch-error', words.tooBig);
    error('batch-error', '');
    setReading(true);
    try {
      const bytes = await files[0].arrayBuffer();
      const text = new TextDecoder('utf-8', {fatal: true}).decode(bytes);
      if (mode === 'batch' && !el('dialog').open) importRows(text);
    } catch (ex) {
      error('batch-error', words.invalidFile(ex.name === 'TypeError' ? '' : ex.message));
    } finally {
      setReading(false);
    }
  }

  function connectImport() {
    click('choose', () => el('csv').click());
    click('template', () => ui.download('page-kit-example.csv', ui.tableCSV([kit.example(lang)]).data, 'text/csv'));
    for (const action of ['dragover', 'drop']) {
      document.addEventListener(action, event => {
        if (event.dataTransfer.types.includes('Files')) event.preventDefault();
      });
    }
    on('csv', 'change', () => {
      const files = Array.from(el('csv').files);
      el('csv').value = '';
      readFile(files);
    });
    on('file-zone', 'dragover', event => {
      event.preventDefault();
      el('file-zone').classList.add('over');
    });
    on('file-zone', 'dragleave', () => el('file-zone').classList.remove('over'));
    on('file-zone', 'drop', event => {
      event.preventDefault();
      el('file-zone').classList.remove('over');
      readFile(event.dataTransfer.files);
    });
    on('sku', 'change', () => chooseProduct(Number(el('sku').value)));
    click('next-sku', () => {
      const index = ui.nextIssue(current());
      if (index !== -1) chooseProduct(index);
      if (el('next-sku').hidden) el('sku').focus();
    });
    click('revert', () => confirmChange(words.revertTitle, words.revertInfo, words.revert, restoreProduct));
  }

  function privateDialog() {
    const batch = mode === 'batch';
    el('save-csv').hidden = !batch;
    el('csv-note').hidden = !batch;
    if (batch) {
      const {issue} = ui.tableCSV(current().rows);
      el('save-csv').disabled = Boolean(issue);
      put('csv-note', words[issue ?? 'csvFields']);
    }
    modal('details', words.privateTitle);
  }

  async function copySummary() {
    const field = el('safe-text');
    try {
      await navigator.clipboard.writeText(field.value);
      put('copied', words.copied);
    } catch {
      field.focus();
      field.select();
      put('copied', words.clipboard);
    }
  }

  function connectDialogs() {
    click('help', () => modal('method', words.how));
    click('close', () => el('dialog').close());
    click('cancel', () => el('dialog').close());
    click('replace', () => {
      el('dialog').close();
      pending();
      pending = null;
    });
    on('dialog', 'close', () => {
      if (el('dialog').open) return;
      pending = null;
      el('safe-text').value = '';
    });
    click('share', () => {
      el('safe-text').value = kit.share(current().result, lang);
      put('copied', '');
      modal('summary', words.summaryTitle);
    });
    click('copy-text', copySummary);
    click('save-summary', () => ui.download('page-kit-summary.md', el('safe-text').value, 'text/markdown'));
    click('private', privateDialog);
    click('save-csv', () => {
      const {data} = ui.tableCSV(current().rows);
      if (data) ui.download('page-kit-edited.csv', data, 'text/csv');
      el('dialog').close();
    });
    click('save-report', () => {
      ui.download('page-kit-private.json', JSON.stringify(current().result, null, 2), 'application/json');
      el('dialog').close();
    });
  }

  function start() {
    ui.language(lang, words);
    tabs.set('single', tab([{sku: 'manual', reference: '', draft: ''}]));
    tabs.set('batch', tab([]));
    demo();
    ui.observeEditors();
    modes.forEach(key => click('mode-' + key, () => changeMode(key)));
    on('modes', 'keydown', navigate);
    for (const field of fields) {
      on(field, 'input', () => edit(field));
      on(field, 'keydown', event => {
        if (event.key !== 'Enter' || !(event.ctrlKey || event.metaKey) || event.isComposing) return;
        event.preventDefault();
        check();
      });
    }
    click('prev-finding', () => move(-1));
    click('next-finding', () => move(1));
    click('locate', () => ui.focusDraft(current().result.items[current().index].findings[current().position].excerpt));
    click('revision', changeExample);
    click('check', check);
    click('language', switchLanguage);
    connectImport();
    connectDialogs();
    render();
  }

  if (!kit) {
    error('fatal', words.missing);
    document.querySelectorAll('button, textarea').forEach(node => { node.disabled = true; });
  } else {
    start();
  }
}
