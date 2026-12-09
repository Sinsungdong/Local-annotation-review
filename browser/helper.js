// 화면 검수용 브라우저 헬퍼
// ---------------------------------------------------------------------------
// plan_screen_review 가 만든 계획(sheets)을 받아, 열려 있는 라벨링 페이지의
// 영상에서 각 프레임을 떠 한 장의 시트(캔버스)로 합친다. 영상 원본을 내려받지
// 않고, 이미 로그인된 페이지의 <video> 를 그대로 쓴다.
//
// 사용:
//   1) 라벨링 툴에서 해당 할당 영상이 열린 탭에서 이 스크립트를 1회 주입
//   2) await sheet(계획.sheets[i], 계획.fps) → 시트 1장 렌더 → 스크린샷
// ---------------------------------------------------------------------------

window.v = document.querySelector('video');
if (!window.v) { throw new Error('이 페이지에서 video 요소를 찾지 못했습니다.'); }
v.pause(); v.muted = true; v.controls = false;
document.body.style.cssText = 'margin:0;background:#000';

let cv = document.getElementById('__review_cv');
if (!cv) { cv = document.createElement('canvas'); cv.id = '__review_cv'; document.body.appendChild(cv); }
cv.width = 1920; cv.height = 1080;
cv.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;object-fit:contain;z-index:99999;background:#000';

// 한 시트 렌더: {cols, rows, items:[{frame, label}, ...]}, fps
window.sheet = async (s, fps) => {
  const ctx = cv.getContext('2d');
  ctx.fillStyle = '#000'; ctx.fillRect(0, 0, 1920, 1080);
  const W = 1920 / s.cols, H = 1080 / s.rows, fsz = Math.round(H / 12);
  for (let i = 0; i < s.items.length; i++) {
    const { frame, label } = s.items[i];
    await new Promise(r => {
      v.addEventListener('seeked', r, { once: true });
      v.currentTime = (frame - 0.5) / fps;   // 라벨은 1-base, 영상은 0-base
    });
    const x = (i % s.cols) * W, y = Math.floor(i / s.cols) * H;
    ctx.drawImage(v, x, y, W, H);
    ctx.fillStyle = 'rgba(0,0,0,.7)'; ctx.fillRect(x, y, W, fsz + 12);
    ctx.fillStyle = '#ff0'; ctx.font = `bold ${fsz}px sans-serif`;
    ctx.fillText(`${label}  F${frame}`, x + 8, y + fsz + 2);
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 3; ctx.strokeRect(x, y, W, H);
  }
  return s.items.length;
};

'ready';
