import { useEffect, useRef, useState } from "react";
import { referenceSirens } from "../data/posters";

// Both the React report and the news detail use the same data-poster index.
export default function PosterViewer() {
  const dialog = useRef(null);
  const [poster, setPoster] = useState(null);
  useEffect(() => {
    const app = document.getElementById("app");
    function open(event) {
      const trigger = event.target.closest("[data-poster]");
      if (trigger)
        setPoster(referenceSirens[Number(trigger.dataset.poster)] ?? null);
    }
    app.addEventListener("click", open);
    return () => app.removeEventListener("click", open);
  }, []);
  useEffect(() => {
    if (poster) dialog.current.showModal();
  }, [poster]);
  if (!poster) return null;
  return (
    <dialog
      ref={dialog}
      className="poster-dialog"
      id="siren-original-dialog"
      aria-label={poster.title + " 원본"}
      onClose={() => setPoster(null)}
    >
      <div className="poster-close-bar">
        <button
          type="button"
          data-close-poster
          aria-label="원본 이미지 닫기"
          onClick={() => dialog.current.close()}
        >
          ×
        </button>
      </div>
      <img src={poster.img} alt={poster.title + " 원본"} />
    </dialog>
  );
}
