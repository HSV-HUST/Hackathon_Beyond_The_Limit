const $ = id => document.getElementById(id);
const icons = {
  upload: 'M12 16V3m-6 6 6-6 6 6M3 15v5h18v-5',
  download: 'M12 3v13m-6-6 6 6 6-6M3 16v5h18v-5',
  file: 'M5 2h9l5 5v15H5zM14 2v6h5M9 12h6m-6 4h4',
  play: 'M6 4v16l13-8z',
  layers: 'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  pie: 'M10 3a9 9 0 1 0 11 11H10zM14 2v8h8a9 9 0 0 0-8-8',
  square: 'M3 3h18v18H3zM3 10l7-7M3 17 17 3M6 21 21 6M13 21l8-8',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2'
};
for (const host of document.querySelectorAll('[data-icon]')) {
  const key = host.dataset.icon;
  const size = key === 'upload' ? 25 : 17;
  host.innerHTML = `<svg width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"
    fill="${key === 'play' ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="1.8"
    stroke-linecap="round" stroke-linejoin="round"><path d="${icons[key]}"/></svg>`;
}

const number = (value, digits = 0) => value.toLocaleString('vi-VN', {
  minimumFractionDigits: digits, maximumFractionDigits: digits
});
let data, result, busy = false, zoom = 1;
const metricIds = ['sets', 'usage', 'waste', 'elapsed', 'method'];
function setStatus(text, state = '') {
  $('status').textContent = text;
  $('status').className = state;
}
function clearLayout(message) {
  result = null;
  $('message').textContent = message;
  $('count').textContent = '';
  $('viewport').replaceChildren();
  $('legend').replaceChildren();
  $('tip').hidden = true;
  for (const id of metricIds) $(id).textContent = '—';
  $('export').disabled = true;
  setZoom(1);
}
function busyState(value) {
  busy = value;
  for (const id of ['drop','sample','file','limit']) $(id).disabled = value;
  $('run').disabled = value || !data;
  $('runText').textContent = value ? 'Đang xếp rập…' : 'Chạy xếp rập';
}
function showError(error) {
  clearLayout(error.message);
  setStatus('Có lỗi', 'bad');
}
async function loadFile(file) {
  if (busy || !file) return;
  busyState(true);
  data = null;
  $('name').textContent = file.name;
  $('name').title = file.name;
  for (const id of ['size','types','quantity']) $(id).textContent = '—';
  clearLayout('Đang đọc dữ liệu…');
  try {
    if (file.size > 2097152) throw Error('Tệp quá lớn. Hãy chọn tệp JSON dưới 2 MB.');
    const input = JSON.parse((await file.text()).replace(/^\uFEFF/, ''));
    if (!Number.isInteger(input?.L) || !Number.isInteger(input.W) ||
        input.L <= 0 || input.W <= 0 || !Array.isArray(input.pieces) ||
        !input.pieces.length || input.pieces.some(p => !Number.isInteger(p?.quantity) || p.quantity < 1)) {
      throw Error('Kiểm tra kích thước L, W và danh sách pieces trong JSON đầu vào.');
    }
    data = input;
    $('size').textContent = number(data.L) + ' × ' + number(data.W) + ' mm';
    $('types').textContent = data.pieces.length;
    $('quantity').textContent = data.pieces.reduce((total,p) => total + p.quantity, 0);
    setStatus('Sẵn sàng');
    $('message').textContent = 'Chọn “Chạy xếp rập” để tạo sơ đồ.';
  } catch (error) {
    showError(error instanceof SyntaxError ? Error('Tệp JSON sai cú pháp.') : error);
  } finally {
    busyState(false);
  }
}

function setZoom(factor) {
  zoom = Math.min(6, Math.max(1, factor));
  $('reset').textContent = Math.round(zoom * 100) + '%';
  $('minus').disabled = !result || zoom <= 1;
  $('plus').disabled = !result || zoom >= 6;
  $('reset').disabled = !result;
  const view = $('viewport');
  const svg = view.firstElementChild;
  if (!svg) return;
  const [x,y] = [(view.scrollLeft + view.clientWidth / 2) / view.scrollWidth,
                 (view.scrollTop + view.clientHeight / 2) / view.scrollHeight];
  svg.style.width = view.clientWidth * zoom + 'px';
  svg.style.height = view.clientHeight * zoom + 'px';
  view.scrollLeft = x * view.scrollWidth - view.clientWidth / 2;
  view.scrollTop = y * view.scrollHeight - view.clientHeight / 2;
}
$('plus').onclick = () => setZoom(zoom + 0.5);
$('minus').onclick = () => setZoom(zoom - 0.5);
$('reset').onclick = () => setZoom(1);
new ResizeObserver(() => setZoom(zoom)).observe($('viewport'));

function drawLayout() {
  // Reuse the renderer's sheet and axis labels, keeping controls outside the drawing.
  const svg = new DOMParser().parseFromString(result.svg, 'image/svg+xml').documentElement;
  const sheet = svg.querySelector('g');
  const frame = sheet.querySelector('rect');
  const transform = sheet.transform.baseVal;
  const offset = transform.getItem(0).matrix;
  const scale = transform.getItem(1).matrix.a;
  const w = Number(frame.getAttribute('width')) * scale;
  const h = Number(frame.getAttribute('height')) * scale;
  for (const child of [...svg.children]) {
    if (child === sheet || child.localName === 'title') continue;
    const y = Number(child.getAttribute('y'));
    if (child.localName !== 'text' || y < offset.f - 18 || y > offset.f + h + 50) child.remove();
    else child.setAttribute('fill','#536864');
  }
  svg.setAttribute('viewBox', [offset.e - 64,offset.f - 34,w + 108,h + 84].join(' '));
  $('viewport').replaceChildren(document.importNode(svg, true));
  const shapes = $('viewport').querySelectorAll('[data-set]');
  const groups = new Map();
  for (const shape of shapes) {
    const id = shape.getAttribute('data-set');
    if (!groups.has(id) || shape.getAttribute('data-gap') === 'false') groups.set(id,shape.getAttribute('fill'));
    const title = shape.querySelector('title');
    const tip = title.textContent;
    title.remove();
    shape.addEventListener('pointermove', event => {
      const rect = $('stage').getBoundingClientRect();
      $('tip').textContent = tip;
      $('tip').hidden = false;
      $('tip').style.left = Math.min(event.clientX - rect.left + 10, rect.width - $('tip').offsetWidth - 6) + 'px';
      $('tip').style.top = Math.max(4,event.clientY - rect.top - 42) + 'px';
    });
    shape.addEventListener('pointerleave', () => $('tip').hidden = true);
  }
  let selected = null;
  for (const [id, color] of [...groups].sort(([a],[b]) => a-b)) {
    const button = document.createElement('button');
    const swatch = document.createElement('i');
    swatch.style.background = color;
    button.append(swatch, 'Bộ ' + id);
    button.setAttribute('aria-pressed','false');
    button.onclick = () => {
      selected = selected === id ? null : id;
      for (const other of $('legend').children) other.setAttribute('aria-pressed', String(other === button && !!selected));
      for (const shape of shapes) shape.style.opacity = selected && shape.getAttribute('data-set') !== selected ? '.14' : '1';
    };
    $('legend').append(button);
  }
  setZoom(1);
}

function display(response) {
  result = response;
  $('method').textContent = result.method;
  $('message').textContent = '';
  $('sets').textContent = result.sets;
  $('usage').textContent = number(result.usage * 100, 2) + '%';
  $('waste').textContent = number(result.waste, 2);
  $('elapsed').textContent = number(result.elapsed, 3);
  for (const [id,unit] of [['waste','mm²'],['elapsed','s']]) {
    const small = document.createElement('small');
    small.textContent = ' ' + unit;
    $(id).append(small);
  }
  setStatus(!result.valid ? 'Có vi phạm' : result.sets ? 'Hợp lệ' : 'Chưa xếp được bộ nào',
            !result.valid ? 'bad' : result.sets ? 'ok' : '');
  $('count').textContent = result.valid ? result.pieces + ' mảnh đã xếp' : result.errors.join(' • ');
  drawLayout();
  $('export').disabled = false;
}
async function run() {
  if (busy || !data || !$('limit').reportValidity()) return;
  busyState(true);
  clearLayout('Đang tính vị trí các mảnh…');
  setStatus('Đang chạy');
  const start = performance.now();
  const timer = setInterval(() => {
    $('message').textContent = 'Đang xếp rập · ' + number((performance.now() - start)/1000, 1) + ' s';
  }, 200);
  try {
    const response = await fetch('/solve', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({data,limit:$('limit').valueAsNumber})});
    const payload = await response.json();
    if (!response.ok) throw Error(payload.error);
    display(payload);
  } catch (error) {
    showError(error instanceof TypeError ? Error('Không thể hiển thị kết quả. Kiểm tra máy chủ cục bộ.') : error);
  } finally {
    clearInterval(timer);
    busyState(false);
  }
}
async function sample() {
  if (busy) return;
  busyState(true);
  try {
    const response = await fetch('/sample.json');
    if (!response.ok) throw Error('Không tải được tệp mẫu.');
    const file = new File([await response.blob()], 'ao-mau.json');
    busyState(false);
    await loadFile(file);
    await run();
  } catch (error) {
    busyState(false);
    showError(error);
  }
}
$('file').onchange = event => {
  loadFile(event.target.files[0]);
  event.target.value = '';
};
$('drop').onclick = () => $('file').click();
$('drop').ondragover = event => {
  event.preventDefault();
  if (!busy) $('drop').classList.add('drag');
};
$('drop').ondragleave = () => $('drop').classList.remove('drag');
$('drop').ondrop = event => {
  event.preventDefault();
  $('drop').classList.remove('drag');
  loadFile(event.dataTransfer.files[0]);
};
$('sample').onclick = sample;
$('run').onclick = run;
$('export').onclick = () => {
  if (!result) return;
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([result.svg],{type:'image/svg+xml'}));
  link.download = $('name').textContent.replace(/\.json$/i,'') + '.svg';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
};
sample();
