import { useEffect, useRef, useState } from "react";
import { referenceSirens } from "../data/posters";
import { clearNewsCache } from "../features/newsApi";

const MIN_ZOOM = 1;
const MAX_ZOOM = 3;
const ZOOM_STEP = 0.5;

// 화면 안에 포스터가 꼭 맞게 들어가는 크기(확대의 기준 크기)
function fitSize(natural) {
  const maxW = Math.min(window.innerWidth * 0.94, 520) - 32;
  const maxH = window.innerHeight * 0.92 - 96;
  const scale = Math.min(maxW / natural.w, maxH / natural.h);
  return { w: Math.floor(natural.w * scale), h: Math.floor(natural.h * scale) };
}

// 확대하면 창도 함께 커진다(화면에 닿을 때까지). 그보다 큰 부분은 끌어서 본다.
function stageSize(box, zoom) {
  const maxW = window.innerWidth * 0.94 - 32;
  const maxH = window.innerHeight * 0.92 - 96;
  return { width: Math.min(box.w * zoom, maxW), height: Math.min(box.h * zoom, maxH) };
}

// 확대한 포스터가 창보다 클 때만 끌어서 이동할 수 있다.
function canPan(box, zoom) {
  const maxW = window.innerWidth * 0.94 - 32;
  const maxH = window.innerHeight * 0.92 - 96;
  return box.w * zoom > maxW || box.h * zoom > maxH;
}

// Both the React report and the news detail use the same data-poster index.
export default function PosterViewer() {
  const dialog = useRef(null);
  const [poster, setPoster] = useState(null);
  const [zoom, setZoom] = useState(MIN_ZOOM);
  const [natural, setNatural] = useState(null);
  const [failed, setFailed] = useState(false);
  const stage = useRef(null);
  const drag = useRef(null);
  const [dragging, setDragging] = useState(false);
  useEffect(() => {
    const app = document.getElementById("app");
    function open(event) {
      const trigger = event.target.closest("[data-poster]");
      if (!trigger) return;
      setZoom(MIN_ZOOM);
      setNatural(null);
      setFailed(false);
      // 서버 사이렌: 이미지 주소를 직접 전달받아 확대합니다
      if (trigger.dataset.posterSrc) {
        setPoster({
          img: trigger.dataset.posterSrc,
          title: trigger.dataset.posterTitle || "사이렌",
        });
        return;
      }
      setPoster(referenceSirens[Number(trigger.dataset.poster)] ?? null);
    }
    app.addEventListener("click", open);
    return () => app.removeEventListener("click", open);
  }, []);
  useEffect(() => {
    // 이미 열려 있으면 다시 열지 않는다(showModal 중복 호출은 오류를 낸다)
    if (poster && dialog.current && !dialog.current.open) dialog.current.showModal();
  }, [poster]);
  // 창 크기가 바뀌면 화면에 맞는 크기를 다시 계산한다
  const [, setViewport] = useState(0);
  useEffect(() => {
    if (!poster) return undefined;
    const onResize = () => setViewport((n) => n + 1);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [poster]);
  if (!poster) return null;
  // 이미지를 불러오지 못했을 때는 확대·축소를 하지 않는다
  const change = (next) => {
    if (failed) return;
    setZoom(Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, next)));
  };
  const fit = zoom === MIN_ZOOM;
  const box = natural ? fitSize(natural) : null;
  // 확대한 상태에서 마우스로 끌어 이동
  const startDrag = (e) => {
    if (fit || !box || !canPan(box, zoom) || e.pointerType !== "mouse" || e.button !== 0) return;
    const el = stage.current;
    drag.current = {
      x: e.clientX,
      y: e.clientY,
      left: el.scrollLeft,
      top: el.scrollTop,
    };
    el.setPointerCapture(e.pointerId);
    setDragging(true);
  };
  const moveDrag = (e) => {
    const d = drag.current;
    if (!d) return;
    stage.current.scrollLeft = d.left - (e.clientX - d.x);
    stage.current.scrollTop = d.top - (e.clientY - d.y);
  };
  const endDrag = () => {
    drag.current = null;
    setDragging(false);
  };
  return (
    <dialog
      ref={dialog}
      className="poster-dialog"
      id="siren-original-dialog"
      aria-label={poster.title + " 원본"}
      onClose={() => setPoster(null)}
      onClick={(e) => {
        // 어두운 배경을 누르면 닫는다(안쪽 여백은 좌표로 구분)
        const r = e.currentTarget.getBoundingClientRect();
        const inside = e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom;
        if (!inside) dialog.current?.close();
      }}
      onKeyDown={(e) => {
        if (e.key === "+" || e.key === "=") change(zoom + ZOOM_STEP);
        if (e.key === "-") change(zoom - ZOOM_STEP);
        if (e.key === "0") change(MIN_ZOOM);
      }}
    >
      <div className="poster-close-bar">
        <div className="poster-zoom" role="group" aria-label="이미지 확대 조절">
          <button
            type="button"
            aria-label="축소"
            disabled={failed || zoom <= MIN_ZOOM}
            onClick={() => change(zoom - ZOOM_STEP)}
          >
            −
          </button>
          <button
            type="button"
            aria-label="원래 크기로"
            disabled={failed || fit}
            onClick={() => change(MIN_ZOOM)}
          >
            {Math.round(zoom * 100)}%
          </button>
          <button
            type="button"
            aria-label="확대"
            disabled={failed || zoom >= MAX_ZOOM}
            onClick={() => change(zoom + ZOOM_STEP)}
          >
            +
          </button>
        </div>
        <button
          type="button"
          data-close-poster
          aria-label="원본 이미지 닫기"
          onClick={() => dialog.current.close()}
        >
          ×
        </button>
      </div>
      <div
        ref={stage}
        className="poster-stage"
        style={box ? stageSize(box, zoom) : undefined}
        onPointerDown={startDrag}
        onPointerMove={moveDrag}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
      >
        {failed ? (
          <p role="alert" style={{ margin: 0, padding: "40px 16px", textAlign: "center", fontSize: 14 }}>
            이미지를 불러오지 못했습니다. 이미지 주소가 만료됐을 수 있어요.
            <br />
            창을 닫고 소식을 다시 열어 주세요.
          </p>
        ) : (
        <img
          key={poster.img}
          src={poster.img}
          alt={poster.title + " 원본"}
          onError={() => {
            // 서버 이미지 주소는 10분 뒤 만료된다. 캐시를 비워 다시 열면 새 주소를 받게 한다
            if (String(poster.img).startsWith("http")) clearNewsCache();
            setFailed(true);
          }}
          onLoad={(e) =>
            setNatural({
              w: e.currentTarget.naturalWidth,
              h: e.currentTarget.naturalHeight,
            })
          }
          draggable={false}
          style={{
            userSelect: "none",
            cursor: fit ? "zoom-in" : box && canPan(box, zoom) ? (dragging ? "grabbing" : "grab") : "default",
            // 크기를 재기 전에는 모달 폭을 넘지 않게 한다(모바일에서 우측이 잘리던 문제)
            ...(!box && { maxWidth: "calc(94vw - 32px)", height: "auto" }),
            ...(box && {
              width: box.w * zoom,
              height: "auto",
              maxWidth: "none",
              maxHeight: "none",
            }),
          }}
          onClick={() => {
            if (fit) change(2);
          }}
        />
        )}
      </div>
    </dialog>
  );
}
