/* The guide's stage renderers: the reagent, equipment and per-sample rows, and the
   stage form's submission. Classic script: the page's inline handlers call these by
   name, and the data it reads (SESSION, STAGE_LOTS, DRAFT, EQUIPMENT, SAMPLE_CARD)
   are page globals defined before it. Exported as PFAS.stage. */
  /* The designer page loads this script without the guide's data: each global
     falls back to an empty value (a var redeclaration keeps a value already set). */
  var STAGE_LOTS = (typeof STAGE_LOTS === 'undefined') ? null : STAGE_LOTS;
  var DRAFT = (typeof DRAFT === 'undefined') ? null : DRAFT;
  var EQUIPMENT = (typeof EQUIPMENT === 'undefined') ? [] : EQUIPMENT;
  var SAMPLE_CARD = (typeof SAMPLE_CARD === 'undefined') ? {column: '', rows: []} : SAMPLE_CARD;
  var PEDIGREE = (typeof PEDIGREE === 'undefined') ? {} : PEDIGREE;
  /* ── Utilities ────────────────────────────────────────────────────── */
  var esc = window.PFAS.components.esc;
  /* today is the laboratory's day when the page gives it: an expiry date is
     then expired from its own day on, and "soon" within 30 days of it */
  var DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
  function daysFromLabToday(d) {
    var t = PFAS.components.labToday();
    if (!t || !DAY_RE.test(d || '')) return null;
    return (Date.parse(d + 'T00:00:00Z') - Date.parse(t + 'T00:00:00Z')) / 864e5;
  }
  function todayISO() { return PFAS.components.labToday() || new Date().toISOString().slice(0,10); }
  /* out of date when its expiry is the lab's day or before: a lot is
     expired on its expiry date (lot_expiry.py judges it again) */
  function isExpired(d) {
    var n = daysFromLabToday(d);
    if (n !== null) return n <= 0;
    return !!d && DAY_RE.test(d) && d <= todayISO();
  }
  function expClass(d) {
    if (!d) return '';
    var n = daysFromLabToday(d);
    if (n !== null) return n <= 0 ? 'exp-expired' : (n <= 30 ? 'exp-warn' : '');
    return '';
  }

  /* ═══════════════════════════════════════════════════════════════════
     REAGENT ROWS -- every lot is picked from the inventory ("Bench phase 2"): usable lots only, suggestions first, the
     lab's last pick for the role preselected. Name, lot and expiry come from
     the inventory record; the server re-reads them on completion.
     ═══════════════════════════════════════════════════════════════════ */
  var LOTS = (STAGE_LOTS && STAGE_LOTS.lots) || [];
  var LOT_BY_KEY = {};
  LOTS.forEach(function(l) { LOT_BY_KEY[l.key] = l; });
  var reagentData = [];

  /* what the method sets for each role at this worksheet's matrix, the worksheet's
     members, the roles the method does not use here, and the lot statuses */
  var QUANTITIES = (STAGE_LOTS && STAGE_LOTS.quantities) || {};
  var NOT_USED = (STAGE_LOTS && STAGE_LOTS.not_used) || [];
  var LOT_ICONS = (STAGE_LOTS && STAGE_LOTS.icons) || {};
  var MEMBER_COUNT = (STAGE_LOTS && STAGE_LOTS.members) || 0;
  var STATUS_CHOICES = (STAGE_LOTS && STAGE_LOTS.status_choices) ||
    [['', 'Acceptable'], ['exhausted', 'Consumed'], ['quarantine', 'Quarantine']];
  var LOT_GROUPS = (STAGE_LOTS && STAGE_LOTS.groups) || {};
  /* each status's picture, by its value (the words are STATUS_CHOICES') */
  var STATUS_ICONS = (STAGE_LOTS && STAGE_LOTS.status_icons) || {};
  var allLots = false;
  var LOT_CELLS = ['lot', 'left', 'qty', 'total', 'source', 'status'];

  function lotRow(role, key, group) {
    var l = LOT_BY_KEY[key] || null;
    var q = QUANTITIES[role] || null;
    var per = q && q.amount !== null && q.amount !== undefined ? String(q.amount) : '';
    return { group: group || 'reagent',
             role: role || '', key: l ? l.key : '', kind: l ? l.kind : '',
             inventory_uid: l ? l.uid : '', name: l ? l.name : (role || ''),
             lot: l ? l.lot : '', expiry: l ? l.expiry : '',
             qty_per: per, qty_method: per, qty_unit: q ? (q.unit || '') : ((l && l.unit) || ''),
             qty_basis: q ? (q.basis || 'worksheet') : 'worksheet',
             qty_used: '', status: 'ok', new_status: '',
             not_used: NOT_USED.indexOf(role) >= 0, use_anyway: false };
  }

  /* a total as text: the figure times the members (or the worksheet's own) with its unit */
  function shown(v) {
    var t = Number(v).toFixed(6).replace(/0+$/, '').replace(/\.$/, '');
    return t === '' || t === '-0' ? '0' : t;
  }
  function totalText(r) {
    var n = parseFloat(r.qty_per);
    if (!isFinite(n) || !String(r.qty_per).trim()) return '';
    var t = r.qty_basis === 'member' ? n * MEMBER_COUNT : n;
    return (shown(t) + ' ' + (r.qty_unit || '')).replace(/\s+$/, '');
  }
  function perSampleShown() {
    return reagentData.some(function(r) { return r.qty_basis === 'member'; });
  }

  var ROLE_INFO = (STAGE_LOTS && STAGE_LOTS.roles) || {};
  if (DRAFT && DRAFT.reagents) {
    /* A completion refused for want of a deviation note: reopen on exactly
       what was entered. */
    DRAFT.reagents.forEach(function(d) {
      var row = lotRow(d.role, d.from_inventory ? (d.kind + ':' + d.inventory_uid) : '', d.group);
      if (!d.from_inventory) { row.name = d.name || row.name; row.lot = d.lot || ''; }
      if (d.qty_per !== undefined) {
        row.qty_per = d.qty_per || '';
        row.qty_unit = d.qty_unit || row.qty_unit;
      } else if (d.qty_used) {
        /* a figure kept as text ("3 mL"): its number and unit */
        var m = /^\s*([0-9]*\.?[0-9]+)\s*(.*)$/.exec(String(d.qty_used));
        row.qty_per = m ? m[1] : '';
        if (m && m[2]) row.qty_unit = m[2];
      } else {
        row.qty_per = '';
      }
      row.use_anyway = !!d.use_anyway;
      row.new_status = d.new_status || '';
      reagentData.push(row);
    });
    /* a role the method does not use here and the draft does not carry stays a Not used row */
    var kept = {};
    DRAFT.reagents.forEach(function(d) { kept[d.role] = true; });
    NOT_USED.forEach(function(role) {
      if (!kept[role]) reagentData.push(lotRow(role, '', ((STAGE_LOTS && STAGE_LOTS.consumable_order) || []).indexOf(role) >= 0 ? 'consumable' : 'reagent'));
    });
  } else {
    /* In the stage's own order (a JSON object's key order is not kept). */
    ((STAGE_LOTS && STAGE_LOTS.role_order) || []).forEach(function(role) {
      reagentData.push(lotRow(role, (ROLE_INFO[role] || {}).default));
    });
    ((STAGE_LOTS && STAGE_LOTS.consumable_order) || []).forEach(function(role) {
      reagentData.push(lotRow(role, (ROLE_INFO[role] || {}).default, 'consumable'));
    });
  }

  function addReagentRow(group) {
    reagentData.push(lotRow('', '', group));
    renderReagents();
  }

  function pickLot(i, key) {
    var keep = reagentData[i];
    var row = lotRow(keep.role, key, keep.group);
    ['qty_per', 'qty_unit', 'qty_basis', 'qty_method', 'use_anyway', 'new_status'].forEach(function(k) { row[k] = keep[k]; });
    if (!keep.qty_unit && row.qty_unit) { row.qty_unit = lotRow(keep.role, key, keep.group).qty_unit; }
    reagentData[i] = row;
    renderReagents();
  }

  function lotLabel(l) {
    /* the select shows the lot number only: the item is the row's heading
       (or the group the option sits in) and the expiry is read in its own cell */
    return l.lot || l.name;
  }

  function lotOptions(r) {
    var info = ROLE_INFO[r.role] || {suggested: []};
    var sugg = {}, html = '\u003coption value="">\u2014 choose a lot \u2014\u003c/option>';
    var opt = function(l) {
      return '\u003coption value="' + esc(l.key) + '"' + (l.key === r.key ? ' selected' : '') + '>' +
             esc(lotLabel(l)) + '\u003c/option>';
    };
    if (info.suggested.length) {
      html += '\u003coptgroup label="Suggested">';
      info.suggested.forEach(function(k) { sugg[k] = 1; if (LOT_BY_KEY[k]) html += opt(LOT_BY_KEY[k]); });
      html += '\u003c/optgroup>';
    }
    /* every other usable lot, under the name of its item, so a lot number
       is never read without the item it belongs to; with List every usable lot off, only
       the lots of the items the role names (and the lot already chosen) */
    var same = {};
    ((LOT_GROUPS[r.role] || {}).same_item || []).forEach(function(k) { same[k] = 1; });
    var narrow = !allLots && info.suggested.length;
    var groups = [], by = {};
    LOTS.forEach(function(l) {
      if (sugg[l.key]) return;
      if (narrow && !same[l.key] && l.key !== r.key) return;
      if (!by[l.name]) { by[l.name] = []; groups.push(l.name); }
      by[l.name].push(l);
    });
    groups.forEach(function(name) {
      html += '\u003coptgroup label="' + esc(name) + '">';
      by[name].forEach(function(l) { html += opt(l); });
      html += '\u003c/optgroup>';
    });
    return html;
  }

  /* the chosen lot's in-date chip (amber within 30 days of its expiry) */
  function lotLine(r) {
    if (!r.key || !r.expiry) return '';
    var ec = expClass(r.expiry);
    var chip = ec === 'exp-expired' ? ['badge-fail', 'Out of date'] : [ec === 'exp-warn' ? 'badge-warn' : 'badge-ok', 'In date'];
    return '\u003cspan class="badge ' + chip[0] + '">' + chip[1] + '\u003c/span>';
  }

  var DASH = '\u003cspan class="eg-cell-text">&#8212;\u003c/span>';

  function unitSelect(r, i) {
    var q = QUANTITIES[r.role] || {};
    var units = (q.units && q.units.length) ? q.units : (r.qty_unit ? [r.qty_unit] : []);
    if (r.qty_unit && units.indexOf(r.qty_unit) < 0) units = units.concat([r.qty_unit]);
    if (!units.length) return '';
    return '\u003cselect class="reagent-unit-sel" aria-label="Unit"' +
      ' onchange="reagentData[' + i + '].qty_unit=this.value;syncReagents();renderReagents()">' +
      units.map(function(u) { return '\u003coption' + (u === r.qty_unit ? ' selected' : '') + '>' + esc(u) + '\u003c/option>'; }).join('') +
      '\u003c/select>';
  }

  function sourceIcon(r) {
    if (r.qty_method === '' || r.qty_method === undefined) return DASH;
    var same = String(r.qty_per) === String(r.qty_method);
    return (LOT_ICONS[same ? 'src-method' : 'src-changed'] || (same ? 'Method' : 'Changed'));
  }

  /* the ten cells of a lot row in their fixed order; the words are the table's header */
  function lotCells(r, i) {
    var off = r.not_used && !r.use_anyway;
    var cells = {};
    var l = LOT_BY_KEY[r.key];
    /* a role the method does not use here: its state in words, switched on or off from the row's menu */
    cells['lot'] = off
      ? (LOT_ICONS['not-used'] || '') + '\u003cspan class="reagent-role">' + esc(r.role) + '\u003c/span> ' +
        '\u003cspan class="eg-use-state">Not used\u003c/span>'
      : (r.not_used ? '\u003cspan class="eg-use-state">Used anyway\u003c/span> ' : '') +
        (r.role ? '\u003cspan class="reagent-role">' + esc(r.role) + '\u003c/span>'
                : '\u003cinput class="reagent-role-field" type="text" aria-label="Used for"' +
                  ' value="' + esc(r.role) + '" oninput="reagentData[' + i + '].role=this.value;syncReagents()"/>') +
        '\u003cselect id="eg-lot-' + i + '" class="reagent-lot-sel pfas-pick" aria-label="Lot" onchange="pickLot(' + i + ',this.value)"' +
        (l ? ' title="' + esc(lotLabel(l)) + '"' : '') + '>' + lotOptions(r) + '\u003c/select>' +
        /* under the list, in the same cell, one layout at every width: the chosen lot number in full
           on its own line (the capped list may cut it, and it is what the analyst checks against the
           bottle), then its expiry and chip together on the line under it */
        (r.key ? '\u003cspan class="eg-lot-no">' + esc(r.lot || (l && l.lot) || '') + '\u003c/span>' +
                 (r.expiry ? '\u003cspan class="eg-lot-expiry">' + esc(r.expiry) + ' ' + lotLine(r) + '\u003c/span>' : '') : '');
    cells['left'] = !off && l && l.left ? esc(l.left) : (off || !r.key ? DASH : 'no count');
    cells['qty'] = off ? DASH :
      '\u003cinput class="pfas-num reagent-qty-field" type="text" inputmode="decimal" aria-label="Quantity used"' +
      ' value="' + esc(r.qty_per) + '" oninput="reagentData[' + i + '].qty_per=this.value;syncReagents();syncTotal(' + i + ')"/>' +
      unitSelect(r, i);
    cells['total'] = off ? DASH : '\u003cspan class="eg-cell-text" data-total="' + i + '">' + (totalText(r) ? esc(totalText(r)) : '&#8212;') + '\u003c/span>';
    cells['source'] = off ? DASH : sourceIcon(r);
    /* the status the lot is left in, as its word with its picture; it is set from the row's menu */
    var st = statusChoice(r.new_status);
    cells['status'] = '\u003cspan class="eg-lot-status' + (r.new_status ? ' is-flagged' : '') + '" data-status="' + esc(st[0]) + '">' +
      (STATUS_ICONS[st[0]] || '') + esc(st[1]) + '\u003c/span>';
    return LOT_CELLS.map(function(k) { return '\u003ctd data-cell="' + k + '">' + cells[k] + '\u003c/td>'; }).join('');
  }

  /* A lot row's actions are its menu (PFAS.components.rows): scan the label,
     receive a lot that is not in the inventory yet, and take the row out. No
     button stands in the row. */
  function statusChoice(value) {
    return STATUS_CHOICES.filter(function(c) { return c[0] === (value || ''); })[0] || STATUS_CHOICES[0];
  }

  function lotActions(r) {
    var acts = [];
    /* a role with no lot chosen yet is switched on as an item, one with its lot as that lot */
    if (r.not_used && !r.use_anyway) acts.push({label: r.key ? 'Use this lot' : 'Use this item', event: 'lot-use'});
    if (!(r.not_used && !r.use_anyway)) {
      acts.push({label: 'Scan the label', event: 'lot-scan'});
      acts.push({label: 'Receive a new lot', event: 'lot-receive'});
    }
    if (r.not_used && r.use_anyway) acts.push({label: 'Do not use', event: 'lot-unuse'});
    /* the lot's status after the stage: each one it is not in now */
    STATUS_CHOICES.forEach(function(c) {
      if (c[0] !== (r.new_status || '')) acts.push({label: 'Status: ' + c[1], event: 'lot-status|' + c[0]});
    });
    acts.push({label: 'Remove', event: 'lot-remove', danger: true});
    return acts;
  }

  /* ONE table row per lot */
  function lotTr(r, i) {
    return '\u003ctr class="eg-lot-row' + (r.not_used && !r.use_anyway ? ' is-not-used' : '') + '" data-lot-row="' + i + '"' +
      ' data-row-actions="' + esc(JSON.stringify(lotActions(r))) + '">' + lotCells(r, i) + '\u003c/tr>';
  }

  /* a lot row's menu entry: the row names its place in reagentData */
  function lotRowAction(e) {
    var d = e.detail || {}, tr = d.row, tb = e.currentTarget || (tr && tr.parentNode);
    if (!tr || !tr.getAttribute || String(d.name || '').indexOf('lot-') !== 0) return;
    var i = Number(tr.getAttribute('data-lot-row'));
    if (!(i >= 0 && i < reagentData.length)) return;
    if (d.name === 'lot-scan') { scanReagentLot(i); return; }
    if (d.name === 'lot-receive') {
      openReceive(i);
      var rx = document.getElementById((reagentData[i].group || 'reagent') + '-receive'), first = rx && rx.querySelector('input');
      if (first && first.focus) first.focus();
      return;
    }
    if (d.name === 'lot-remove') { reagentData.splice(i, 1); renderReagents(); }
    else if (d.name.indexOf('lot-status|') === 0) flagReagent(i, d.name.slice('lot-status|'.length));
    else if (d.name === 'lot-use' || d.name === 'lot-unuse') { reagentData[i].use_anyway = d.name === 'lot-use'; renderReagents(); }
    refocusRow(tb, i, 'data-lot-row');
  }

  /* after a menu entry redraws a table, the focus goes back to the row now at the same
     place (the one before it when the last went), else to the table's Add button */
  function refocusRow(tb, i, attr) {
    if (!tb || !tb.querySelectorAll) return;
    var rows = Array.prototype.filter.call(tb.querySelectorAll('tr[' + attr + ']'), function(r) { return r.focus; });
    var at = rows.filter(function(r) { return Number(r.getAttribute(attr)) >= i; })[0] || rows[rows.length - 1];
    if (at) { at.focus(); return; }
    var card = tb.closest ? tb.closest('.eg-card') : null;
    var add = card && card.querySelector('.reagent-add, .pfas-add-row');
    if (add && add.focus) add.focus();
  }

  function syncTotal(i) {
    var el = document.querySelector('[data-total="' + i + '"]');
    var t = totalText(reagentData[i]);
    if (el) el.textContent = t || '\u2014';
  }

  function setAllLots(on) {
    allLots = !!on;
    renderReagents();
  }

  function renderReagents() {
    var boxes = {reagent: document.getElementById('reagent-rows'),
                 consumable: document.getElementById('consumable-rows')};
    Object.keys(boxes).forEach(function(g) { if (boxes[g]) boxes[g].innerHTML = ''; });
    reagentData.forEach(function(r, i) {
      var el = boxes[r.group] || boxes.reagent;
      if (!el) return;
      var tr = document.createElement('tr');
      tr.className = 'eg-lot-row' + (r.not_used && !r.use_anyway ? ' is-not-used' : '');
      tr.setAttribute('data-lot-row', i);
      tr.setAttribute('data-row-actions', JSON.stringify(lotActions(r)));
      tr.innerHTML = lotCells(r, i);
      el.appendChild(tr);
    });
    /* a lot being received is a form under its table, never a row of it */
    Object.keys(boxes).forEach(function(g) {
      var rx = document.getElementById(g + '-receive');
      if (!rx) return;
      rx.innerHTML = '';
      reagentData.forEach(function(r, i) {
        if (r.receiving && (boxes[r.group] ? r.group : 'reagent') === g) rx.innerHTML += receiveForm(i, r.receiving);
      });
    });
    /* each table hears its rows' menu entries once, and its rows get their menu */
    Object.keys(boxes).forEach(function(g) {
      var tb = boxes[g];
      if (!tb) return;
      if (!tb.__egLotActions && tb.addEventListener) { tb.__egLotActions = true; tb.addEventListener('pfas:row-action', lotRowAction); }
      initRowMenus(tb);
    });
    syncReagents();
  }

  function flagReagent(i, val) {
    reagentData[i].new_status = val;
    renderReagents();
  }

  /* A GS1 label (GTIN, lot, expiry) is read by the vendored parser; any
     other code is matched as it is. */
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function readLabel(code) {
    var out = {raw: (code || '').trim(), lot: '', expiry: '', gtin: ''};
    try {
      (parseBarcode(out.raw).parsedCodeItems || []).forEach(function(it) {
        if (it.ai === '10') out.lot = String(it.data);
        if (it.ai === '01') out.gtin = String(it.data);
        if ((it.ai === '17' || it.ai === '15') && it.data instanceof Date && !out.expiry)
          out.expiry = it.data.getFullYear() + '-' + pad2(it.data.getMonth() + 1) + '-' + pad2(it.data.getDate());
      });
    } catch (e) { /* not GS1: matched as typed */ }
    return out;
  }

  /* The lot a label names: its GS1 lot number, else the stored barcode,
     else a lot number the code contains. */
  function findLot(label) {
    var c = label.raw.toLowerCase(), lot = label.lot.toLowerCase(), hit = null;
    LOTS.forEach(function(l) { if (!hit && lot && (l.lot || '').toLowerCase() === lot) hit = l; });
    LOTS.forEach(function(l) { if (!hit && c && (l.barcode || '').toLowerCase() === c) hit = l; });
    LOTS.forEach(function(l) {
      var v = (l.lot || '').toLowerCase();
      if (!hit && !lot && v && c.indexOf(v) !== -1) hit = l;
    });
    return hit;
  }

  /* A scan never overwrites a lot already chosen. The lot a label names goes to the row of
     the table that already holds it, else a row whose role suggests that lot or its item and
     has no lot yet, else any row with no lot yet, else a new row; a code the inventory does
     not know is received into a row with no lot yet, else a new row. A row being received,
     and a role the method does not use here, are never taken. -1: a new row. */
  function placeLot(l, group) {
    var free = function(r) {
      return (r.group || 'reagent') === group && !(r.not_used && !r.use_anyway) && !r.receiving;
    };
    var hit = -1;
    if (l) {
      reagentData.forEach(function(r, i) { if (hit < 0 && free(r) && r.key === l.key) hit = i; });
      reagentData.forEach(function(r, i) {
        if (hit >= 0 || !free(r) || r.key) return;
        var sugg = (ROLE_INFO[r.role] || {}).suggested || [], same = (LOT_GROUPS[r.role] || {}).same_item || [];
        if (sugg.indexOf(l.key) >= 0 || same.indexOf(l.key) >= 0) hit = i;
      });
    }
    reagentData.forEach(function(r, i) { if (hit < 0 && free(r) && !r.key) hit = i; });
    return hit;
  }

  function putScanned(i, label, l) {
    if (l) pickLot(i, l.key);
    else openReceive(i, label);
  }

  /* the row's own Scan the label: into the row when it has no lot or holds that lot; a scan
     that would overwrite its lot goes where Scan a label puts it */
  function scanReagentLot(i) {
    openScanModal(function(result) {
      var label = readLabel(result), l = findLot(label), r = reagentData[i];
      if (!r) return;
      if (!r.key || (l && r.key === l.key)) { putScanned(i, label, l); return; }
      var group = r.group || 'reagent', j = placeLot(l, group);
      if (j < 0) { reagentData.push(lotRow('', '', group)); j = reagentData.length - 1; }
      putScanned(j, label, l);
    });
  }

  /* Scan a label, under a lot table */
  function scanIntoTable(group) {
    openScanModal(function(result) {
      var label = readLabel(result), l = findLot(label), i = placeLot(l, group);
      if (i < 0) { reagentData.push(lotRow('', '', group)); i = reagentData.length - 1; }
      putScanned(i, label, l);
    });
  }

  /* DB2: a lot not in the inventory is received here, in the stage. */
  function openReceive(i, label) {
    var r = reagentData[i];
    label = label || {raw: '', lot: '', expiry: '', gtin: ''};
    r.receiving = {name: r.role || '', lot: label.lot || (label.raw && !label.gtin ? label.raw : ''),
                   expiry: label.expiry, barcode: label.raw,
                   category: r.group === 'consumable' ? 'Consumable' : '', supplier: '', cat_number: '',
                   error: ''};
    renderReagents();
  }

  function receiveForm(i, rc) {
    var f = function(k, ph, type) {
      return '\u003cinput type="' + (type || 'text') + '" placeholder="' + ph + '" value="' + esc(rc[k] || '') + '"' +
             ' oninput="reagentData[' + i + '].receiving.' + k + '=this.value"/>';
    };
    return '\u003cdiv class="receive-box is-full">\u003cstrong>Receive a new lot into the inventory' +
      (reagentData[i].role ? ': ' + esc(reagentData[i].role) : '') + '\u003c/strong>' +
      '\u003cdiv class="receive-grid">' + f('name', 'Item name') + f('lot', 'Lot number') +
      f('expiry', 'Expiry', 'date') + f('conditions', 'Storage conditions') +
      // a core Supplier (core_lists.py)
      '\u003cselect onchange="reagentData[' + i + '].receiving.supplier=this.value">\u003coption value="">Supplier\u003c/option>' +
      SUPPLIERS.map(function(s) { return '\u003coption' + (s === rc.supplier ? ' selected' : '') + '>' + esc(s) + '\u003c/option>'; }).join('') +
      '\u003c/select>' + f('cat_number', 'Catalogue #') +
      '\u003cselect onchange="reagentData[' + i + '].receiving.category=this.value">\u003coption value="">Category\u003c/option>' +
      CATEGORIES.map(function(c) { return '\u003coption value="' + esc(c[0]) + '"' + (c[0] === rc.category ? ' selected' : '') + '>' + esc(c[1]) + '\u003c/option>'; }).join('') +
      '\u003c/select>\u003c/div>' +
      (rc.error ? '\u003cdiv class="reagent-miss">' + esc(rc.error) + '\u003c/div>' : '') +
      '\u003cbutton type="button" class="btn-sm btn-primary" onclick="submitReceive(' + i + ')">Receive and use this lot\u003c/button> ' +
      '\u003cbutton type="button" class="btn-sm btn-secondary" onclick="reagentData[' + i + '].receiving=null;renderReagents()">Cancel\u003c/button>' +
      '\u003c/div>';
  }

  function submitReceive(i) {
    var rc = reagentData[i].receiving, body = new URLSearchParams();
    body.append('action', 'receive_lot'); body.append('batch_uid', BATCH_UID);
    body.append('name', rc.name || ''); body.append('lot_number', rc.lot || '');
    body.append('expiry', rc.expiry || ''); body.append('supplier', rc.supplier || '');
    body.append('cat_number', rc.cat_number || ''); body.append('category', rc.category || '');
    body.append('barcode', rc.barcode || '');
    body.append('storage_conditions', rc.conditions || '');
    var tok = document.querySelector('input[name=_authenticator]');
    if (tok) body.append('_authenticator', tok.value);
    fetch(SELF_URL, {method: 'POST', body: body, credentials: 'same-origin'})
      .then(function(resp) { return resp.json(); })
      .then(function(res) {
        if (!res.ok) { rc.error = res.error || 'The lot wasn\'t received.'; renderReagents(); return; }
        LOTS.push(res.lot); LOT_BY_KEY[res.lot.key] = res.lot;
        reagentData[i].receiving = null;
        pickLot(i, res.lot.key);
      })
      .catch(function() { rc.error = 'The lot wasn\'t received, because the server didn\'t answer.'; renderReagents(); });
  }

  function syncReagents() {
    var el = document.getElementById('reagents_json_field');
    /* a role the method does not use here goes only when the analyst switched it on */
    if (el) el.value = JSON.stringify(reagentData.filter(function(r) { return !(r.not_used && !r.use_anyway); }).map(function(r) {
      return {group: r.group, role: r.role, kind: r.kind, inventory_uid: r.inventory_uid, name: r.name,
              lot: r.lot, expiry: r.expiry, qty_per: r.qty_per, qty_unit: r.qty_unit, qty_basis: r.qty_basis,
              qty_method: r.qty_method, use_anyway: r.use_anyway, qty_used: totalText(r), status: r.status,
              new_status: r.new_status};
    }));
  }

  /* ═══════════════════════════════════════════════════════════════════
     EQUIPMENT S/N GRID
     ═══════════════════════════════════════════════════════════════════ */
  var equipmentSNs = (DRAFT && DRAFT.equipment_sns) || {};

  /* A balance or pipette is chosen from the units registered in Facility QC,
     with today's verification / calibration shown; anything else (or a unit
     not registered yet) keeps a serial number field. */
  function renderEquipment() {
    var el = document.getElementById('eq-grid');
    if (!el) return;
    el.innerHTML = '';
    (EQUIPMENT || []).forEach(function(eq, i) {
      var label = eq.label, cur = equipmentSNs[label] || '';
      /* the worksheet's manifold is not chosen here; the unit last used for the family is
         preselected until the analyst picks another */
      if (eq.locked) cur = eq.locked;
      else if (!cur && eq.pick) cur = eq.pick;
      equipmentSNs[label] = cur;
      var known = eq.units.some(function(u) { return u.serial === cur; });
      var div = document.createElement('div');
      div.className = 'eq-field';
      if (eq.locked) {
        /* one unit, the worksheet's: shown, never changed here */
        var lu = eq.units.filter(function(u) { return u.serial === cur; })[0];
        div.innerHTML = '\u003clabel for="eq-unit-' + i + '">' + esc(label) + '\u003c/label>' +
          '\u003cselect id="eq-unit-' + i + '" disabled>' +
          '\u003coption value="' + esc(cur) + '" selected>' + esc((lu ? lu.name + ' \u00b7 S/N ' : 'S/N ') + cur) + '\u003c/option>\u003c/select>' +
          '\u003cspan class="eq-hint eg-locked">' + (eq.locked_icon || '') + ' ' + esc(eq.locked_words || '') + '\u003c/span>';
        el.appendChild(div);
        return;
      }
      if (eq.named) {
        /* the form names these items: only they are offered, an item out of calibration
           or out of service is shown greyed with its reason and cannot be picked */
        var usable = eq.units.filter(function(u) { return !u.disabled; });
        if (!known && eq.units.length === 1 && usable.length === 1) { cur = usable[0].serial; equipmentSNs[label] = cur; }
        else if (cur && !known) { cur = ''; equipmentSNs[label] = ''; }
        var nh = '\u003clabel for="eq-unit-' + i + '">' + esc(label) + '\u003c/label>' +
          '\u003cselect id="eq-unit-' + i + '" onchange="pickUnit(' + i + ',this.value)">' +
          '\u003coption value="">\u2014 choose \u2014\u003c/option>' +
          eq.units.map(function(u) {
            return '\u003coption value="' + esc(u.serial) + '"' + (u.serial === cur ? ' selected' : '') +
                   (u.disabled ? ' disabled' : '') + '>' +
                   esc(u.name + ' \u00b7 S/N ' + u.serial + (u.note ? ' \u00b7 ' + u.note : '')) + '\u003c/option>';
          }).join('') + '\u003c/select>';
        div.innerHTML = nh;
        el.appendChild(div);
        return;
      }
      /* the equipment's name labels the control under it: the list of
         units when there is one, else the serial number box */
      var html = '\u003clabel for="eq-' + (eq.units.length ? 'unit' : 'sn') + '-' + i + '">' + esc(label) + '\u003c/label>';
      if (eq.units.length) {
        html += '\u003cselect id="eq-unit-' + i + '" onchange="pickUnit(' + i + ',this.value)">' +
          '\u003coption value="">\u2014 choose the ' + esc(eq.family) + ' \u2014\u003c/option>' +
          eq.units.map(function(u) {
            return '\u003coption value="' + esc(u.serial) + '"' + (u.serial === cur ? ' selected' : '') + '>' +
                   esc(u.name + ' \u00b7 S/N ' + u.serial + ' \u00b7 ' + u.note +
                       (!u.ok && eq.family === 'balance' ? ' \u00b7 cannot be used' : '')) + '\u003c/option>';
          }).join('') +
          '\u003coption value="__other__"' + (cur && !known ? ' selected' : '') + '>Not listed (type the serial)\u003c/option>' +
          '\u003c/select>';
        if (cur && known) {
          var u = eq.units.filter(function(x) { return x.serial === cur; })[0];
          if (!u.ok) html += '\u003cspan class="exp-expired">' + esc(u.note) + '\u003c/span>';
        }
      } else if (eq.family) {
        html += '\u003cspan class="eq-hint">No ' + esc(eq.family) + ' registered under Equipment\u003c/span>';
      }
      if (!eq.units.length || (cur && !known) || eq.other) {
        html += '\u003cinput type="text" id="eq-sn-' + i + '" placeholder="Serial number"' +
                ' aria-label="' + esc(label) + ', serial number" value="' + esc(known ? '' : cur) + '"' +
                ' oninput="equipmentSNs[EQUIPMENT[' + i + '].label]=this.value;syncEquipment()"/>';
      }
      div.innerHTML = html;
      el.appendChild(div);
    });
    syncEquipment();
    applyReadUnits();
  }

  /* The unit beside a reading linked to an instrument follows the item picked for its
     type: one unit is shown fixed, two or more are a select (the first preselected, or
     the unit already recorded). Each is posted with its Sample ID and column. An item
     with no unit gives a reading no unit; the sample amount keeps its typed box. */
  function applyReadUnits() {
    if (!document.querySelectorAll) return;
    document.querySelectorAll('.eg-read-unit').forEach(function(host) {
      var label = host.getAttribute('data-read-with'), key = host.getAttribute('data-read-key'), col = host.getAttribute('data-unit-col'),
          sid = host.getAttribute('data-member');
      var old = host.querySelector('[data-col]');
      var cur = old ? old.value : (host.getAttribute('data-current') || '');
      /* the stored words are the type's title or the stage's label; both are one family */
      var all = EQUIPMENT || [];
      var eq = all.filter(function(e) { return e.label === label; })[0];
      if (!eq && key) {
        var fam = all.filter(function(e) { return e.family === key; });
        eq = fam.filter(function(e) { return equipmentSNs[e.label]; })[0] || fam[0];
      }
      var item = eq ? eq.units.filter(function(u) { return u.serial === equipmentSNs[eq.label]; })[0] : null;
      var opts = ((item && item.units) || []).slice();
      if (opts.length && cur && opts.indexOf(cur) < 0) opts.unshift(cur);
      var attrs = ' data-member="' + esc(sid) + '" data-col="' + esc(col) + '"';
      if (!opts.length) {
        host.innerHTML = col === 'amount_unit' ? '\u003cinput type="text" size="4"' + attrs + ' value="' + esc(cur) + '" aria-label="Unit, ' + esc(sid) + '"/>' : '';
      } else if (opts.length === 1) {
        host.innerHTML = '\u003cspan class="eg-unit">' + esc(opts[0]) + '\u003c/span>\u003cinput type="hidden"' + attrs + ' value="' + esc(opts[0]) + '"/>';
      } else {
        var pick = opts.indexOf(cur) >= 0 ? cur : opts[0];
        host.innerHTML = '\u003cselect class="eg-unit-pick pfas-unit-pick"' + attrs + ' aria-label="Unit, ' + esc(sid) + '">' + opts.map(function(u) {
          return '\u003coption' + (u === pick ? ' selected' : '') + '>' + esc(u) + '\u003c/option>';
        }).join('') + '\u003c/select>';
      }
    });
  }

  function pickUnit(i, serial) {
    var eq = EQUIPMENT[i];
    eq.other = (serial === '__other__');
    equipmentSNs[eq.label] = eq.other ? '' : serial;
    renderEquipment();
    if (SAMPLE_CARD.column === 'spe_port') renderSamples();
  }

  /* Additional equipment: any label the stage does not plan, kept in the
     same label -> serial map the stage stores */
  var extraEquipment = Object.keys(equipmentSNs).filter(function(label) {
    return !(EQUIPMENT || []).some(function(eq) { return eq.label === label; });
  }).map(function(label) { return {name: label, serial: equipmentSNs[label] || ''}; });

  function addExtraEquipment() {
    extraEquipment.push({name: '', serial: ''});
    renderExtraEquipment();
  }

  function removeExtraEquipment(i) {
    extraEquipment.splice(i, 1);
    renderExtraEquipment();
  }

  /* A list a person adds to is a table: one row per item, its typed boxes in the
     cells and its actions in the row's menu (PFAS.components.rows). Its first cell
     is text that names the item, so a right click there opens the menu (a right
     click in a text box keeps the browser's own). The rows hear their menu's
     entries on their table body, once. */
  /* the shared row menus (pfas-components.js) on the rows under `root`, when the page has them:
     a page or a test that loads this script alone draws its rows without menus */
  function initRowMenus(root) {
    var api = typeof PFAS !== 'undefined' && PFAS && PFAS.components && PFAS.components.rows;
    if (api && root) api.init(root);
    /* rows drawn again keep their table's centred columns of boxes (the shared alignBoxColumns) */
    if (api && root && root.closest && PFAS.components.alignBoxes) PFAS.components.alignBoxes(root.closest('table'));
    /* a table drawn after the page started tells its scroll box its pins' widths too */
    if (api && root && PFAS.components.pins) PFAS.components.pins((root.closest && root.closest('.pfas-scroll-x')) || root);
  }
  function rowMenus(tb, handler) {
    if (!tb) return;
    if (!tb.__egRowActions && tb.addEventListener) { tb.__egRowActions = true; tb.addEventListener('pfas:row-action', handler); }
    initRowMenus(tb);
  }
  var REMOVE_ROW = [{label: 'Remove', event: 'item-remove', danger: true}];

  function renderExtraEquipment() {
    var el = document.getElementById('eq-extra');
    if (!el) return;
    el.innerHTML = '';
    extraEquipment.forEach(function(x, i) {
      var tr = document.createElement('tr');
      tr.className = 'eq-extra-row';
      if (tr.setAttribute) {
        tr.setAttribute('data-item', i);
        tr.setAttribute('data-row-actions', JSON.stringify(REMOVE_ROW));
      }
      tr.innerHTML = '\u003ctd class="eg-cell-text is-fit">' + (i + 1) + '\u003c/td>' +
        '\u003ctd>\u003cinput type="text" id="eq-extra-name-' + i + '" aria-label="Equipment, item ' + (i + 1) + '" placeholder="Name" value="' + esc(x.name) + '"' +
        ' oninput="extraEquipment[' + i + '].name=this.value;syncEquipment()"/>\u003c/td>' +
        '\u003ctd>\u003cinput type="text" list="eq-register" placeholder="Serial number" aria-label="Serial number, item ' + (i + 1) + '"' +
        ' value="' + esc(x.serial) + '" oninput="extraEquipment[' + i + '].serial=this.value;syncEquipment()"/>\u003c/td>';
      el.appendChild(tr);
    });
    rowMenus(el, function(e) {
      var d = e.detail || {}, i = d.row && d.row.getAttribute ? Number(d.row.getAttribute('data-item')) : -1;
      if (d.name === 'item-remove' && i >= 0 && i < extraEquipment.length) { removeExtraEquipment(i); refocusRow(el, i, 'data-item'); }
    });
    syncEquipment();
  }

  function syncEquipment() {
    var planned = {};
    (EQUIPMENT || []).forEach(function(eq) { planned[eq.label] = equipmentSNs[eq.label] || ''; });
    extraEquipment.forEach(function(x) {
      var name = (x.name || '').trim();
      if (name && !(name in planned)) planned[name] = (x.serial || '').trim();
    });
    equipmentSNs = planned;
    var el = document.getElementById('equipment_sns_json_field');
    if (el) el.value = JSON.stringify(equipmentSNs);
  }

  /* ═══════════════════════════════════════════════════════════════════
     SOLUTIONS PREPARED
     ═══════════════════════════════════════════════════════════════════ */
  var solutionsData = [];

  function addSolutionRow() {
    solutionsData.push({name:'', lot:'', conc:'', volume_ml:'', expiry:'', analyst:''});
    renderSolutions();
  }

  function renderSolutions() {
    var el = document.getElementById('sol-rows');
    if (!el) return;
    el.innerHTML = '';
    var box = function(i, key, words, attrs, type) {
      return '\u003ctd>\u003cinput type="' + (type || 'text') + '" aria-label="' + words + ', Solution ' + (i + 1) + '" value="' + esc(solutionsData[i][key] || '') + '"' +
             (attrs || '') + ' oninput="solutionsData[' + i + '].' + key + '=this.value;' +
             (key === 'name' ? 'autoSolLot(' + i + ')' : 'syncSolutions()') + '"/>\u003c/td>';
    };
    solutionsData.forEach(function(s, i) {
      var tr = document.createElement('tr');
      tr.className = 'sol-row';
      if (tr.setAttribute) {
        tr.setAttribute('data-item', i);
        tr.setAttribute('data-row-actions', JSON.stringify([
          {label: 'Print label', event: 'sol-label'}, {label: 'Add to the inventory', event: 'sol-inventory'}].concat(REMOVE_ROW)));
      }
      tr.innerHTML = '\u003ctd class="eg-cell-text is-fit">Solution ' + (i + 1) + '\u003c/td>' +
        box(i, 'name', 'Name') + box(i, 'lot', 'Lot', ' id="sol-lot-' + i + '"') +
        box(i, 'conc', 'Concentration', ' placeholder="100 ng/mL"') +
        box(i, 'volume_ml', 'Volume (mL)', ' step="0.1"', 'number') +
        box(i, 'expiry', 'Expiry', ' id="sol-exp-' + i + '"', 'date') +
        box(i, 'storage', 'Storage', ' placeholder="-20°C"');
      el.appendChild(tr);
    });
    rowMenus(el, function(e) {
      var d = e.detail || {}, i = d.row && d.row.getAttribute ? Number(d.row.getAttribute('data-item')) : -1;
      if (!(i >= 0 && i < solutionsData.length)) return;
      if (d.name === 'sol-label') printLabel(i);
      else if (d.name === 'sol-inventory') saveSolutionToInventory(i);
      else if (d.name === 'item-remove') { solutionsData.splice(i, 1); renderSolutions(); refocusRow(el, i, 'data-item'); }
    });
    syncSolutions();
  }

  var MOBILE_PHASE_RE = /methanol|meoh|acetonitrile|acn|water|h2o|mobile.?phase|mph|formic/i;
  function autoSolLot(i) {
    var s = solutionsData[i];
    var t = PFAS.components.labToday(), lot, exp;
    if (t) {
      /* the laboratory's day names the lot and starts its shelf life */
      lot = (s.name||'SOL').toUpperCase().replace(/\W+/g,'_') + '-' + t.slice(2,4) + t.slice(5,7) + t.slice(8,10);
      exp = new Date(t + 'T00:00:00Z');
      if (MOBILE_PHASE_RE.test(s.name||'')) {
        exp.setUTCDate(exp.getUTCDate()+7);
      } else {
        exp.setUTCFullYear(exp.getUTCFullYear()+1);
      }
    } else {
      var d = new Date();
      var yy = String(d.getFullYear()).slice(-2);
      var mm = String(d.getMonth()+1).padStart(2,'0');
      var dd = String(d.getDate()).padStart(2,'0');
      lot = (s.name||'SOL').toUpperCase().replace(/\W+/g,'_') + '-' + yy+mm+dd;
      exp = new Date();
      if (MOBILE_PHASE_RE.test(s.name||'')) {
        exp.setDate(exp.getDate()+7);
      } else {
        exp.setFullYear(exp.getFullYear()+1);
      }
    }
    solutionsData[i].lot = lot;
    document.getElementById('sol-lot-'+i).value = lot;
    solutionsData[i].expiry = exp.toISOString().slice(0,10);
    var expEl = document.getElementById('sol-exp-'+i);
    if (expEl) expEl.value = solutionsData[i].expiry;
    syncSolutions();
  }

  function syncSolutions() {
    var el = document.getElementById('solutions_json_field');
    if (el) el.value = JSON.stringify(solutionsData);
  }

  function printLabel(i) {
    var s = solutionsData[i];
    var params = '?name='+encodeURIComponent(s.name||'')
               + '&lot='+encodeURIComponent(s.lot||'')
               + '&conc='+encodeURIComponent(s.conc||'')
               + '&vol='+encodeURIComponent(s.volume_ml||'')
               + '&exp='+encodeURIComponent(s.expiry||'')
               + '&date='+encodeURIComponent(todayISO())
               + '&back='+encodeURIComponent(window.location.href);
    window.open(LABEL_URL + params, '_blank', 'width=600,height=500');
  }

  function saveSolutionToInventory(i) {
    var s = solutionsData[i];
    /* PARENTAGE. A solution prepared at the bench is a PreparedStandard whose
       parents are this stage's reagent lots -- the
       three-level ISO 17025 6.6 chain. Before this the solution was filed as a
       manufacturer Reagent with no parentage at all.

       inventory_uid is carried through deliberately: it is a real Reagent UID,
       so the link survives a lot-number correction or a rename, which a
       lot-string link does not. Supplier is NOT copied -- the resolved Reagent
       owns it, and duplicating it is what made the old records drift. */
    var parents = [];
    reagentData.forEach(function(r) {
      if (!r.lot && !r.inventory_uid) return;
      parents.push({uid: r.inventory_uid || '', name: r.name || r.role || '',
                    lot: r.lot || '', qty: r.qty_used || '', unit: ''});
    });
    /* a lot out of date today is used only with a reason: the stage's
       deviation note, kept on that parent and checked again when saved */
    var late = reagentData.filter(function(r) { return (r.lot || r.inventory_uid) && isExpired(r.expiry); });
    var reason = ((document.getElementById('deviations-field') || {}).value || '').trim();
    if (late.length && !reason) {
      alert('Out of date: ' + late.map(function(r) { return (r.name || r.role || '') + ' lot ' + (r.lot || ''); }).join('; ') +
            '.\n\nWrite the reason it is used in the deviation note, then save the solution again.');
      return;
    }
    if (!parents.length) {
      alert('Record the reagent lots this solution was made from first.\n\n' +
            'A prepared standard with no parentage cannot be traced back to the ' +
            'manufacturer, and the data-review traceability gate will reject it.');
      return;
    }
    var form = document.createElement('form');
    form.method = 'post';
    form.action = SELF_URL;
    var fields = {action:'prepare_solution', batch_uid:BATCH_UID,
                  sol_name:s.name, sol_lot:s.lot, sol_conc:s.conc,
                  sol_volume:s.volume_ml, sol_storage:s.storage||'',
                  sol_expiry:s.expiry||'', sol_analyst:s.analyst||'',
                  parent_reagents_json:JSON.stringify(parents),
                  sol_expired_reason:late.length ? reason : '',
                  /* The stage's equipment serials, so the solution records what it
                     was MADE WITH without asking the analyst a second time — the
                     information is already on this page. The handler resolves each
                     serial against the Facility QC registry. */
                  equipment_posted:'1',
                  equipment_sns_json:JSON.stringify(equipmentSNs || {})};
    Object.keys(fields).forEach(function(k) {
      var inp = document.createElement('input');
      inp.type = 'hidden'; inp.name = k; inp.value = fields[k]||'';
      form.appendChild(inp);
    });
    document.body.appendChild(form);
    form.submit();
  }

  /* ═══════════════════════════════════════════════════════════════════
     PEDIGREE
     ═══════════════════════════════════════════════════════════════════ */
  var pedData = PEDIGREE || {};  /* {standard_name: [{level, lot, conc, ...}, ...]} */

  var PED_LEVELS = ['CRM / Reference Material', 'Primary Stock', 'Secondary Stock', 'Working Standard'];

  function addPedigreeStandard() {
    var name = prompt('Standard / IS name:');
    if (!name) return;
    pedData[name] = pedData[name] || [];
    if (!pedData[name].length) {
      pedData[name].push({level:'CRM / Reference Material', supplier:'', lot:'', cert_conc:'', cert_date:'', coa:''});
      pedData[name].push({level:'Primary Stock', lot:'', conc:'', volume_ml:'', prepared_by:'', prepared_date:''});
      pedData[name].push({level:'Working Standard', lot:'', conc:'', volume_ml:'', prepared_by:'', prepared_date:''});
    }
    renderPedigree();
  }

  /* a standard's levels are one table: a CRM row records its supplier, certified
     concentration and date and its CoA; a stock or working row its concentration,
     volume, date made and who made it. A cell a level does not record is a dash. */
  var PED_COLUMNS = [['supplier', 'Supplier'], ['lot', 'Lot'], ['conc', 'Concentration (ng/mL)'], ['volume_ml', 'Volume (mL)'],
                     ['date', 'Date'], ['by', 'Made by'], ['coa', 'CoA']];
  var PED_KEYS = {crm: {supplier: 'supplier', lot: 'lot', conc: 'cert_conc', date: 'cert_date', coa: 'coa'},
                  made: {lot: 'lot', conc: 'conc', volume_ml: 'volume_ml', date: 'prepared_date', by: 'prepared_by'}};
  function jsArg(s) { return esc(String(s).replace(/\\/g, '\\\\').replace(/'/g, "\\'")); }

  function renderPedigree() {
    var el = document.getElementById('ped-rows');
    if (!el) return;
    el.innerHTML = '';
    Object.keys(pedData).forEach(function(stdName) {
      var levels = pedData[stdName];
      var div = document.createElement('div');
      div.className = 'ped-standard';
      var html = '\u003ch4>' + esc(stdName) + '\u003c/h4>' +
        '\u003cdiv class="pfas-scroll-x">\u003ctable class="pfas-table pfas-table-form eg-list is-sticky-ends ped-table">\u003cthead>\u003ctr>\u003cth scope="col" class="is-fit">Level\u003c/th>' +
        PED_COLUMNS.map(function(c) { return '\u003cth scope="col">' + c[1] + '\u003c/th>'; }).join('') +
        '\u003c/tr>\u003c/thead>\u003ctbody>';
      levels.forEach(function(lvl, li) {
        var keys = PED_KEYS[(lvl.level.indexOf('CRM') !== -1 || lvl.level.indexOf('Reference') !== -1) ? 'crm' : 'made'];
        html += '\u003ctr class="ped-level" data-ped-std="' + esc(stdName) + '" data-ped-level="' + li + '"' +
                ' data-row-actions="' + esc(JSON.stringify(REMOVE_ROW)) + '">' +
                '\u003ctd class="is-fit">\u003cspan class="ped-level-badge">' + esc(lvl.level) + '\u003c/span>\u003c/td>' +
                PED_COLUMNS.map(function(c) {
                  var key = keys[c[0]];
                  return '\u003ctd>' + (key ? pedField(c[1] + ', ' + lvl.level, stdName, li, key, lvl[key], key.indexOf('date') !== -1 ? 'date' : 'text') : DASH) + '\u003c/td>';
                }).join('') + '\u003c/tr>';
      });
      html += '\u003c/tbody>\u003c/table>\u003c/div>' +
              '\u003cp class="eg-card-tools">' +
              '\u003cbutton type="button" class="btn-sm btn-secondary" onclick="addPedLevel(\'' + jsArg(stdName) + '\')">+ Add a dilution level\u003c/button> ' +
              '\u003cbutton type="button" class="btn-sm btn-secondary" onclick="deletePedStd(\'' + jsArg(stdName) + '\')">Remove this standard\u003c/button>' +
              '\u003c/p>';
      div.innerHTML = html;
      el.appendChild(div);
    });
    rowMenus(el, function(e) {
      var d = e.detail || {}, tr = d.row;
      if (d.name !== 'item-remove' || !tr || !tr.getAttribute || !tr.getAttribute('data-ped-std')) return;
      var std = tr.getAttribute('data-ped-std'), li = Number(tr.getAttribute('data-ped-level'));
      deletePedLevel(std, li);
      var body = Array.prototype.filter.call(el.querySelectorAll('tbody'), function(b) {
        var r = b.querySelector('tr[data-ped-std]');
        return r && r.getAttribute('data-ped-std') === std;
      })[0];
      if (body) refocusRow(body, li, 'data-ped-level');
      else { var add = el.parentNode && el.parentNode.querySelector('.pfas-add-row'); if (add && add.focus) add.focus(); }
    });
    syncPedigree();
  }

  function pedField(label, stdName, li, key, val, type) {
    return '\u003cinput type="' + (type || 'text') + '" aria-label="' + esc(label) + '" value="' + esc(val || '') + '"' +
           ' oninput="updatePed(\'' + jsArg(stdName) + '\',' + li + ',\'' + key + '\',this.value)"/>';
  }

  function updatePed(stdName, li, key, val) {
    if (pedData[stdName] && pedData[stdName][li]) {
      pedData[stdName][li][key] = val;
    }
    syncPedigree();
  }

  function addPedLevel(stdName) {
    if (!pedData[stdName]) return;
    pedData[stdName].push({level:'Secondary Stock', lot:'', conc:'', volume_ml:'', prepared_by:'', prepared_date:''});
    renderPedigree();
  }

  function deletePedLevel(stdName, li) {
    if (pedData[stdName]) { pedData[stdName].splice(li,1); renderPedigree(); }
  }

  function deletePedStd(stdName) {
    delete pedData[stdName];
    renderPedigree();
  }

  function syncPedigree() {
    var el = document.getElementById('pedigree_hidden');
    if (el) el.value = JSON.stringify(pedData);
  }

  /* ═══════════════════════════════════════════════════════════════════
     BARCODE SCANNER MINI-MODAL
     ═══════════════════════════════════════════════════════════════════ */
  var _scanCallback = null;
  var _scanReader   = null;

  function openScanModal(cb) {
    _scanCallback = cb;
    var overlay = document.getElementById('scan-mini-overlay');
    if (!overlay) {
      overlay = document.createElement('div');
      overlay.id = 'scan-mini-overlay';
      overlay.className = 'pfas-modal open';
      overlay.innerHTML =
        '\u003cdiv class="pfas-modal-box is-scan" role="dialog" aria-modal="true" aria-labelledby="scan-mini-h">'+
        '\u003ch2 id="scan-mini-h">Scan Barcode\u003c/h2>'+
        '\u003cvideo id="scan-mini-video" autoplay playsinline muted class="pfas-scan-video">\u003c/video>'+
        '\u003cdiv id="scan-mini-result" class="pfas-scan-result">\u003c/div>'+
        '\u003cdiv class="pfas-scan-actions">'+
          '\u003cbutton type="button" id="scan-mini-use" class="btn btn-primary" disabled onclick="useScanMini()">Use\u003c/button>'+
          '\u003cbutton type="button" class="btn btn-secondary" onclick="closeScanMini()">Cancel\u003c/button>'+
        '\u003c/div>'+
        '\u003c/div>';
      document.body.appendChild(overlay);
    } else {
      overlay.classList.add('open');
    }
    _scanMiniResult = null;
    document.getElementById('scan-mini-result').textContent = 'Point camera at barcode...';
    document.getElementById('scan-mini-use').disabled = true;
    if (typeof ZXingBrowser !== 'undefined') {
      /* @zxing/browser (R11): the returned controls stop the camera. */
      _scanReader = new ZXingBrowser.BrowserMultiFormatReader();
      _scanReader.decodeFromVideoDevice(undefined, 'scan-mini-video', function(res, err) {
        if (res) {
          _scanMiniResult = res.getText();
          document.getElementById('scan-mini-result').innerHTML = '\u003cstrong>' + esc(_scanMiniResult) + '\u003c/strong>';
          document.getElementById('scan-mini-use').disabled = false;
        }
      }).then(function(c) { _scanMiniControls = c; });
    } else {
      document.getElementById('scan-mini-result').textContent = 'ZXing not loaded. Enter lot manually.';
    }
  }

  var _scanMiniResult = null, _scanMiniControls = null;
  function useScanMini() {
    closeScanMini();
    if (_scanCallback && _scanMiniResult) _scanCallback(_scanMiniResult);
  }
  function closeScanMini() {
    if (_scanMiniControls) { try { _scanMiniControls.stop(); } catch(e){} _scanMiniControls = null; }
    _scanReader = null;
    var overlay = document.getElementById('scan-mini-overlay');
    if (overlay) overlay.classList.remove('open');
  }

  /* ═══════════════════════════════════════════════════════════════════
     FORM SUBMISSION
     ═══════════════════════════════════════════════════════════════════ */
  /* the values typed per member: each input of the form that names its Sample ID
     (data-member) and column (data-col) gives one edit; none, none posted */
  function memberEdits(form) {
    var out = [];
    if (!form) return out;
    form.querySelectorAll('[data-member][data-col]').forEach(function(el) {
      out.push({sample_id: el.getAttribute('data-member'), column: el.getAttribute('data-col'),
                value: el.value === undefined || el.value === null ? '' : String(el.value)});
    });
    return out;
  }

  /* What the chemist can see is missing is asked for before the form goes; the
     server checks again at Complete and keeps the entries as a draft if it refuses.
     A drawn table is read from its own boxes, so a typed amount is never reported
     as missing; a row the method asks no portion of is not asked. */
  var MISSING_RE = /: no (sample amount|final extract volume) recorded/;
  function missingValues() {
    var out = [], col = SAMPLE_CARD && SAMPLE_CARD.column;
    if (!col) return out;
    var what = col === 'amount' ? 'sample amount' : 'final extract volume';
    var table = document.querySelector('table[data-form-layout]');
    if (table) {
      if (col !== 'amount' && col !== 'final_volume_ml') return out;     /* ports are judged by the server */
      Array.prototype.forEach.call(table.querySelectorAll('[data-col]'), function(el) {
        if (el.getAttribute('data-col') !== col) return;
        if (!el.getAttribute('data-member')) return;       /* COL and TH header cells carry data-col only */
        var tr = el.parentNode;
        while (tr && tr.tagName !== 'TR') tr = tr.parentNode;
        if (tr && tr.getAttribute('data-no-portion')) return;
        if (!String(el.value || '').trim()) out.push(el.getAttribute('data-member') + ': no ' + what + ' recorded');
      });
      return out;
    }
    sampleRows.forEach(function(r) {
      if (r.sample_id && !String(r.value).trim()) out.push(r.sample_id + ': no ' + what + ' recorded');
    });
    return out;
  }

  function stageWarnings() {
    var out = [];
    reagentData.forEach(function(r) {
      if (r.not_used && !r.use_anyway) return;
      var what = r.role || r.name || 'Item';
      if (!r.lot) out.push(what + ': no lot recorded');
      else if (expClass(r.expiry) === 'exp-expired') out.push(what + ': lot ' + r.lot + ' is expired');
    });
    document.querySelectorAll('#homogenisation-card .cf-hint').forEach(function(h) {
      out.push(h.textContent.trim());
    });
    document.querySelectorAll('#checks-card input[type=checkbox]').forEach(function(c) {
      if (!c.checked) out.push('Not confirmed: ' + c.value);
    });
    return out.concat(missingValues());
  }

  /* The Needs a note list, once shown, follows the values as they are typed: the
     missing-value lines are redrawn, every other line stays as the server wrote it. */
  function refreshNeedsNote() {
    var box = document.getElementById('needs-note'), list = document.getElementById('needs-note-list');
    if (!box || !list || box.hidden) return;
    Array.prototype.slice.call(list.querySelectorAll('li')).forEach(function(li) {
      if (MISSING_RE.test(li.textContent)) list.removeChild(li);
    });
    missingValues().forEach(function(w) {
      var li = document.createElement('li');
      li.textContent = w;
      list.appendChild(li);
    });
    box.hidden = list.querySelectorAll('li').length === 0;
  }

  function wireNeedsNote() {
    var form = document.getElementById('stage-form');
    if (!form || !form.addEventListener) return;
    ['input', 'change'].forEach(function(ev) { form.addEventListener(ev, refreshNeedsNote); });
  }

  function prepStageSubmit() {
    syncReagents();
    syncEquipment();
    syncSolutions();
    var mem = document.getElementById('members_json_field');
    if (mem) mem.value = JSON.stringify(memberEdits(document.getElementById('stage-form')));
    /* Also save pedigree via separate POST if pedigree exists */
    if (Object.keys(pedData).length) {
      syncPedigree();
      /* pedigree_hidden is submitted as part of the stage form */
    }
    return true;
  }

  /* ═══════════════════════════════════════════════════════════════════
     INIT
     ═══════════════════════════════════════════════════════════════════ */
  /* Per-sample table (the extraction record's samples rows): this stage records one
     column; the server merges it by sample id. */
  var sampleRows = ((SAMPLE_CARD && SAMPLE_CARD.rows) || []).map(function(r) {
    return {sample_id: r.sample_id, matrix_type: r.matrix_type || '',
            value: (r[SAMPLE_CARD.column] || ''), unit: r.amount_unit || 'g'};
  });

  /* the SPE manifold's ports: the one picked on this stage, else the one
     an earlier stage recorded (SAMPLE_CARD.ports); none listed, the port
     is typed */
  function portChoices() {
    var found = null;
    (EQUIPMENT || []).forEach(function(eq) {
      if (found || eq.family !== 'SPE manifold') return;
      var u = eq.units.filter(function(x) { return x.serial === equipmentSNs[eq.label]; })[0];
      if (u && u.ports && u.ports.length) found = u.ports;
    });
    return found || SAMPLE_CARD.ports || [];
  }

  function portCell(r, i, ports) {
    var on = ports.some(function(p) { return p.toUpperCase() === String(r.value || '').toUpperCase(); });
    return '\u003cselect class="eg-port-pick" aria-label="SPE port" onchange="sampleRows[' + i + '].value=this.value;syncSamples()">' +
      '\u003coption value="">\u2014\u003c/option>' +
      ports.map(function(p) {
        return '\u003coption value="' + esc(p) + '"' + (p.toUpperCase() === String(r.value || '').toUpperCase() ? ' selected' : '') + '>' + esc(p) + '\u003c/option>';
      }).join('') +
      (r.value && !on ? '\u003coption value="' + esc(r.value) + '" selected>' + esc(r.value) + ' (not on the manifold)\u003c/option>' : '') +
      '\u003c/select>';
  }

  function renderSamples() {
    var tb = document.getElementById('sample-rows');
    if (!tb) return;
    var amount = SAMPLE_CARD.column === 'amount';
    var ports = SAMPLE_CARD.column === 'spe_port' ? portChoices() : [];
    tb.innerHTML = sampleRows.map(function(r, i) {
      return '\u003ctr>\u003ctd>' + (r.isNew ?
          '\u003cinput type="text" value="' + esc(r.sample_id) + '" oninput="sampleRows[' + i + '].sample_id=this.value;syncSamples()"/>' :
          esc(r.sample_id)) + '\u003c/td>\u003ctd>' + esc(r.matrix_type) + '\u003c/td>' +
        '\u003ctd>' + (ports.length ? portCell(r, i, ports) : '\u003cinput ' + (SAMPLE_CARD.column === 'spe_port' ? 'type="text" size="6"' : 'type="number" step="any" min="0"') + ' value="' + esc(r.value) + '"' +
        ' oninput="sampleRows[' + i + '].value=this.value;syncSamples()"/>') + '\u003c/td>' +
        (amount ? '\u003ctd>\u003cselect class="eg-unit-pick" aria-label="Unit" onchange="sampleRows[' + i + '].unit=this.value;syncSamples()">' +
          ['g', 'mL'].map(function(u) { return '\u003coption' + (u === r.unit ? ' selected' : '') + '>' + u + '\u003c/option>'; }).join('') +
          '\u003c/select>\u003c/td>' : '') + '\u003c/tr>';
    }).join('');
    syncSamples();
  }

  function addSampleRow() {
    sampleRows.push({sample_id: '', matrix_type: '', value: '', unit: 'g', isNew: true});
    renderSamples();
  }

  function syncSamples() {
    var el = document.getElementById('samples_json_field');
    if (el) el.value = JSON.stringify(sampleRows.filter(function(r) { return r.sample_id; })
      .map(function(r) { return {sample_id: r.sample_id, value: r.value, unit: r.unit, matrix_type: r.matrix_type}; }));
  }

/* ── The amount's live arithmetic ───────────────────────────────────────────
   The worked bottle volume (to 0.1 mL, half up) and the Check mirror
   amount_checks.bottle_volume and amount_checks.check_state; both are tested
   against one set of cases. The server judges again on completion. */
var PLAIN_NUMBER = /^[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)$/;
var MAX_DIGITS = 20;

function plainParts(text) {
  /* {n, places}: the value as a whole number of its last decimal place, or null */
  var t = String(text === undefined || text === null ? '' : text).replace(/^\s+|\s+$/g, '');
  if (!t || t.length > MAX_DIGITS || !PLAIN_NUMBER.test(t)) return null;
  var neg = t.charAt(0) === '-';
  t = t.replace(/^[+-]/, '');
  var bits = t.split('.');
  var places = bits[1] ? bits[1].length : 0;
  var n = Number((bits[0] || '0') + (bits[1] || ''));
  if (!isFinite(n) || n > 9007199254740991) return null;
  return {n: neg ? -n : n, places: places};
}

function scaleTo(p, places) {
  var f = Math.pow(10, places - p.places);
  return p.n * f;
}

function workedVolume(full, empty) {
  /* (full - empty) / 1.00 g/mL, to 0.1 mL; blank until both masses are plain
     numbers and the empty bottle is the lighter */
  var a = plainParts(full), b = plainParts(empty);
  if (!a || !b) return '';
  var places = Math.max(a.places, b.places, 1);
  var diff = scaleTo(a, places) - scaleTo(b, places);
  if (diff <= 0) return '';
  var tenths = places === 1 ? diff : Math.floor((diff + 5 * Math.pow(10, places - 2)) / Math.pow(10, places - 1));
  var whole = Math.floor(tenths / 10), frac = tenths - whole * 10;
  return whole + '.' + frac;
}

function checkState(value, nom) {
  var p = plainParts(value);
  if (!p) return '';
  var v = p.n / Math.pow(10, p.places);
  if (v <= 0) return '';
  if (!nom || !nom.amount) return 'none';
  if (v >= 5 * nom.amount || v <= nom.amount / 5) return 'slip';
  if (nom.low === null || nom.low === undefined || nom.high === null || nom.high === undefined) return 'none';
  return v < nom.low ? 'under' : v > nom.high ? 'over' : 'ok';
}

function rowNominal(tr) {
  var num = function (a) { var v = tr.getAttribute(a); return v === null || v === '' || v === 'None' ? null : Number(v); };
  var amount = num('data-nominal');
  return amount === null ? null : {amount: amount, low: num('data-low'), high: num('data-high')};
}

function updateAmountRow(tr, icons) {
  /* the worked volume of a weighed bottle, then the row's Check */
  var field = function (col) { return tr.querySelector('[data-col="' + col + '"]'); };
  var amount = field('amount');
  if (!amount) return;
  var full = field('bottle_full_g'), empty = field('bottle_empty_g');
  if (full && empty) amount.value = workedVolume(full.value, empty.value);
  var cell = tr.querySelector('.eg-check');
  if (!cell) return;
  var state = checkState(amount.value, rowNominal(tr));
  cell.setAttribute('data-state', state);
  cell.innerHTML = (icons && icons[state]) || '&#8212;';
}

function wireAmounts(root) {
  var tables = (root || document).querySelectorAll('table[data-entry]');
  Array.prototype.forEach.call(tables, function (table) {
    var icons = {};
    try { icons = JSON.parse(table.getAttribute('data-check-icons') || '{}'); } catch (e) { icons = {}; }
    var rows = table.querySelectorAll('tbody tr');
    Array.prototype.forEach.call(rows, function (tr) {
      var go = function () { updateAmountRow(tr, icons); };
      ['bottle_full_g', 'bottle_empty_g', 'amount'].forEach(function (col) {
        var el = tr.querySelector('[data-col="' + col + '"]');
        if (el && el.addEventListener) { el.addEventListener('input', go); el.addEventListener('change', go); }
      });
      go();
    });
  });
}

/* ── The chlorine checks: each one Negative or Positive, chosen from the row's menu
   (PFAS.components.rows) and posted from the cell's hidden box as the same strings the
   text boxes did. Each check's cell shows its answer as the Result's icon; the secondary
   is offered only after a Positive primary and is cleared after a Negative one; the
   Result is one icon, the diamond when both are Positive. No choice stands in the row. */
function chlorineState(primary, secondary) {
  var p = String(primary || '').toLowerCase(), q = String(secondary || '').toLowerCase();
  if (p === 'negative') return 'clear';
  if (p === 'positive') return q === 'positive' ? 'present' : (q === 'negative' ? 'clear' : '');
  return '';
}

/* one check's answer as its icon: Negative clear; Positive the attention mark, and the
   failure mark only when the Result is positive (extraction_stage.chlorine_check_state) */
function chlorineCheckState(value, result) {
  var v = String(value || '').toLowerCase();
  if (v === 'negative') return 'clear';
  if (v === 'positive') return result === 'present' ? 'present' : 'positive';
  return '';
}

var CHLORINE_WORDS = {chlorine_primary: 'Chlorine', chlorine_secondary: 'Secondary check'};

/* the row's menu: each answer the row can take now, then Clear chlorine once one is set */
function chlorineActions(primary, secondary, choices) {
  var p = String(primary || '').toLowerCase(), q = String(secondary || '').toLowerCase(), acts = [];
  var offer = function (col, cur) {
    choices.forEach(function (ch) {
      if (ch[0] !== cur) acts.push({label: CHLORINE_WORDS[col] + ': ' + ch[1], event: 'chlorine|' + col + '|' + ch[0]});
    });
  };
  offer('chlorine_primary', p);
  if (p === 'positive') offer('chlorine_secondary', q);
  if (p || q) acts.push({label: 'Clear chlorine', event: 'chlorine|clear', danger: true});
  return acts;
}

function updateChlorineRow(tr, icons, choices) {
  var field = function (col) { return tr.querySelector('[data-col="' + col + '"]'); };
  var primary = field('chlorine_primary'), secondary = field('chlorine_secondary');
  if (!primary || !secondary) return;
  if (String(primary.value || '').toLowerCase() !== 'positive') secondary.value = '';
  var result = chlorineState(primary.value, secondary.value);
  [primary, secondary].forEach(function (box) {
    var mark = tr.querySelector('[data-chlorine-col="' + box.getAttribute('data-col') + '"]');
    if (mark) mark.innerHTML = (icons && icons[chlorineCheckState(box.value, result)]) || '&#8212;';
  });
  var cell = tr.querySelector('.eg-chlorine-result');
  if (cell) {
    var state = chlorineState(primary.value, secondary.value);
    cell.setAttribute('data-state', state);
    cell.innerHTML = (icons && icons[state]) || '&#8212;';
  }
  tr.setAttribute('data-row-actions', JSON.stringify(chlorineActions(primary.value, secondary.value, choices)));
}

function chlorineRowAction(e, icons, choices) {
  var d = e.detail || {}, tr = d.row, bits = String(d.name || '').split('|');
  if (!tr || bits[0] !== 'chlorine') return;
  var field = function (col) { return tr.querySelector('[data-col="' + col + '"]'); };
  var set = bits[1] === 'clear' ? {chlorine_primary: '', chlorine_secondary: ''} : {};
  if (bits[1] !== 'clear') set[bits[1]] = bits[2] || '';
  var changed = [];
  Object.keys(set).forEach(function (col) { var b = field(col); if (b) { b.value = set[col]; changed.push(b); } });
  updateChlorineRow(tr, icons, choices);
  /* the form hears the change as it heard the select's (the needs-note list follows it) */
  changed.forEach(function (b) { if (typeof Event === 'function' && b.dispatchEvent) b.dispatchEvent(new Event('change', {bubbles: true})); });
}

function wireChlorine(root) {
  var tables = (root || document).querySelectorAll('table[data-chlorine-icons]');
  Array.prototype.forEach.call(tables, function (table) {
    var icons = {}, choices = [];
    try { icons = JSON.parse(table.getAttribute('data-chlorine-icons') || '{}'); } catch (e) { icons = {}; }
    try { choices = JSON.parse(table.getAttribute('data-chlorine-choices') || '[]'); } catch (e) { choices = []; }
    if (!choices.length) choices = [['negative', 'Negative'], ['positive', 'Positive']];
    var wired = [];
    Array.prototype.forEach.call(table.querySelectorAll('tbody tr'), function (tr) {
      /* a bench row: its checks are hidden boxes beside their marks (a designed row
         draws disabled text boxes and gets no menu) */
      if (!tr.querySelector('.eg-chlorine-mark[data-chlorine-col="chlorine_primary"]') ||
          !tr.querySelector('.eg-chlorine-mark[data-chlorine-col="chlorine_secondary"]')) return;
      updateChlorineRow(tr, icons, choices);
      wired.push(tr);
    });
    if (!wired.length) return;
    if (!table.__egChlorine && table.addEventListener) {
      table.__egChlorine = true;
      table.addEventListener('pfas:row-action', function (e) { chlorineRowAction(e, icons, choices); });
    }
    initRowMenus(table);
    applyShares(table);
  });
}

/* ── Final volume: "Same for all" copies the first filled row to every row once, and a
   value that differs from the method's preset wears the changed Source icon. ────── */
function sameForAll(table) {
  var inputs = table.querySelectorAll('[data-col="final_volume_ml"]');
  var value = '', i;
  for (i = 0; i < inputs.length; i++) { if (String(inputs[i].value || '').trim()) { value = String(inputs[i].value).trim(); break; } }
  if (!value) return 0;
  for (i = 0; i < inputs.length; i++) {
    inputs[i].value = value;
    if (inputs[i].dispatchEvent) inputs[i].dispatchEvent(new Event('input', {bubbles: true}));
  }
  return inputs.length;
}

function wireSources(root) {
  var tables = (root || document).querySelectorAll('table[data-source-icons]');
  Array.prototype.forEach.call(tables, function (table) {
    var icons = {};
    try { icons = JSON.parse(table.getAttribute('data-source-icons') || '{}'); } catch (e) { icons = {}; }
    Array.prototype.forEach.call(table.querySelectorAll('.eg-source'), function (mark) {
      var cell = mark.parentNode, input = cell && cell.querySelector('[data-col]');
      if (!input || !input.addEventListener) return;
      input.addEventListener('input', function () {
        var same = Number(input.value) === Number(mark.getAttribute('data-method'));
        mark.innerHTML = icons[same ? 'method' : 'changed'] || '';
      });
    });
  });
}

function wireSameForAll(root) {
  Array.prototype.forEach.call((root || document).querySelectorAll('[data-same-for-all]'), function (btn) {
    if (!btn.addEventListener) return;
    btn.addEventListener('click', function () {
      var card = btn.closest ? btn.closest('.eg-card') : null;
      var table = card && card.querySelector('table');
      if (table) sameForAll(table);
    });
  });
}

/* ── The form-drawn per-sample table's column widths ─────────────────────────
   A column's share is a whole-number per cent of the card (data-share on its
   <col>); Auto columns split what is left. Every column keeps COL_MIN_PX or
   more, and the table's min-width is the sum of its columns, so a wide table
   scrolls inside its .pfas-scroll-x wrapper instead of the page. */
var COL_MIN_PX = 48;

/* the touch screen's dots cell a row menu adds at each row's end (td.row-plus-cell) gets its
   own <col>, as wide as the shared component draws it (PFAS.components.rows.dotsWidth: the
   touch target on a touch screen, nothing with a mouse); it comes out of the box before the
   shares, and no column goes under its minimum, so the table grows rather than squeeze */
function dotsWidth() {
  var api = typeof PFAS !== "undefined" && PFAS && PFAS.components && PFAS.components.rows;
  return api && api.dotsWidth ? api.dotsWidth() : 0;
}

function dotsCol(table) {
  if (!table.querySelector("td.row-plus-cell, th.row-plus-cell")) { return null; }
  var group = table.querySelector("colgroup");
  if (!group) { return null; }
  var col = group.querySelector("col.row-plus-col");
  if (!col) {
    col = document.createElement("col");
    col.setAttribute("class", "row-plus-col");
    group.appendChild(col);
  }
  return col;
}

function applyShares(table) {
  if (!table || !table.querySelectorAll) { return; }
  var dots = dotsCol(table);
  var cols = Array.prototype.filter.call(table.querySelectorAll("col"), function (c) { return c !== dots; });
  if (!cols.length) { return; }
  var wrap = table.closest ? table.closest(".pfas-scroll-x") : null;
  var dotsPx = dots ? dotsWidth() : 0;
  var avail = Math.max((wrap ? (wrap.clientWidth || wrap.offsetWidth || 0) : 0) - dotsPx, 0);
  var set = 0, autos = 0, i;
  for (i = 0; i < cols.length; i++) {
    var sh = parseFloat(cols[i].getAttribute("data-share"));
    if (sh === sh && sh > 0) { set += sh; } else { autos += 1; }
  }
  var each = autos ? Math.max(100 - set, 0) / autos : 0;
  var total = 0, setCols = [];
  for (i = 0; i < cols.length; i++) {
    var s = parseFloat(cols[i].getAttribute("data-share"));
    var pct = s === s && s > 0 ? s : each;
    /* whole pixels rounded down: rounded to the nearest, ten columns of 74.8 px made a 750 px
       table in a 748 px card and a 2 px sideways scroll */
    var px = Math.max(COL_MIN_PX, Math.floor(avail * pct / 100));
    cols[i].style.width = px + "px";
    total += px;
    setCols.push(s === s && s > 0);
  }
  if (dots) {
    dots.style.width = dotsPx + "px";
    total += dotsPx;
  }
  table.style["min-width"] = total + "px";
  var rows = table.querySelectorAll("tr");
  for (var r = 0; r < rows.length; r++) {
    var cells = rows[r].cells || [];
    for (var c = 0; c < cells.length; c++) {
      if (setCols[c]) { cells[c].classList.add("is-col-set"); } else { cells[c].classList.remove("is-col-set"); }
    }
  }
}

function applyAllShares(root) {
  var tables = (root || document).querySelectorAll("table[data-form-layout]");
  for (var i = 0; i < tables.length; i++) { applyShares(tables[i]); }
}
if (typeof window.addEventListener === "function") {
  window.addEventListener("resize", function () { applyAllShares(); });
  document.addEventListener("DOMContentLoaded", function () {
    applyAllShares(); wireAmounts(); wireChlorine(); wireSources(); wireSameForAll(); wireNeedsNote();
  });
}

window.PFAS = window.PFAS || {};
window.PFAS.stage = {
  renderReagents: renderReagents, renderSamples: renderSamples, renderEquipment: renderEquipment, applyReadUnits: applyReadUnits,
  lotRow: lotRow, lotTr: lotTr, lotActions: lotActions, scanIntoTable: scanIntoTable, lotOptions: lotOptions, lotLine: lotLine, setAllLots: setAllLots, totalText: totalText, prepStageSubmit: prepStageSubmit, memberEdits: memberEdits,
  applyShares: applyShares, workedVolume: workedVolume, checkState: checkState, wireAmounts: wireAmounts,
  chlorineState: chlorineState, chlorineActions: chlorineActions, wireChlorine: wireChlorine, sameForAll: sameForAll, wireSources: wireSources,
  stageWarnings: stageWarnings, refreshNeedsNote: refreshNeedsNote, wireNeedsNote: wireNeedsNote
};
