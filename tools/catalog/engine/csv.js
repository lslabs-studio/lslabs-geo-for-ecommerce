/* LS-Labs local CSV reader. MIT. The same file ships in both independent tools. */
(() => {
  'use strict';

  function cells(text) {
    const rows = [];
    let row = [];
    let field = '';
    let quoted = false;
    let closed = false;

    function endField() {
      row.push(field.trim());
      if (row.length > 128) throw new Error('At most 128 columns are supported.');
      field = '';
      closed = false;
    }

    function endRow() {
      endField();
      if (row.length > 1 || row[0]) rows.push(row);
      if (rows.length > 5001) throw new Error('Use at most 5,000 data rows.');
      row = [];
    }

    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (quoted) {
        if (ch !== '"') field += ch;
        else if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          closed = true;
          quoted = false;
        }
      } else if (ch === ',') endField();
      else if (ch === '\n') endRow();
      else if (ch === '"' && !closed && !field) quoted = true;
      else if (closed || ch === '"') throw new Error('Check quotes in record ' + (rows.length + 1) + '.');
      else field += ch;
    }
    if (quoted) throw new Error('Missing closing quote in record ' + (rows.length + 1) + '.');
    endRow();
    return rows;
  }

  function key(value) {
    return value.trim().toLowerCase().replace(/[\s-]+/gu, '_');
  }

  function parse(text, required, aliases = {}) {
    if (typeof text !== 'string' || new TextEncoder().encode(text).byteLength > 2_000_000) {
      throw new Error('Choose a UTF-8 CSV file up to 2 MB.');
    }
    if (text.includes('\0') || text.includes('\uFFFD')) throw new Error('Save this file as UTF-8 and try again.');
    const [header, ...rows] = cells(text.replace(/^\uFEFF/u,'').replace(/\r\n?/gu,'\n'));
    if (!rows.length) throw new Error('Include the header and at least one row.');
    const names = header.map(key).map(k => Object.hasOwn(aliases,k) ? aliases[k] : k);
    if (names.includes('') || new Set(names).size !== names.length) throw new Error('Use a distinct name for every column.');
    const missing = required.filter(k => !names.includes(k));
    if (missing.length) throw new Error('Missing columns: ' + missing.join(', ') + '.');
    return rows.map((row,index) => {
      if (row.length !== names.length) throw new Error('Check the number of columns in record ' + (index + 2) + '.');
      return Object.fromEntries(names.map((k,j) => [k,row[j]]));
    });
  }

  globalThis.LocalTable = Object.freeze({parse});
})();
