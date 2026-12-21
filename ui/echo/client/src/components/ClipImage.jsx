import React, { useEffect, useState } from "react";
import { api } from "../api.js";
import { T } from "../say.js";

export default function ClipImage({ id, refreshRevision }) {
  const [retry, setRetry] = useState(0);
  const [original, setOriginal] = useState(false);
  const [loaded, setLoaded] = useState(null);
  const [pixels, setPixels] = useState(null);
  const [error, setError] = useState("");
  const key = JSON.stringify([id, retry, refreshRevision]);
  const clip = loaded?.key === key ? loaded.clip : null;
  const dimensions = pixels?.key === key ? pixels : null;

  useEffect(() => {
    let current = true;
    setLoaded(null);
    setPixels(null);
    setError("");
    api.clip(id).then((clip) => {
      if (!current) return;
      if (clip.kind !== "image" || clip.sensitive) {
        setError(T("Esta copia no tiene imagen.", "This copy has no image."));
      } else setLoaded({ key, clip });
    }).catch((reason) => { if (current) setError(reason.message); });
    return () => { current = false; };
  }, [id, retry, refreshRevision, key]);

  useEffect(() => {
    const provide = (event) => event.detail?.provide?.({
      kind: "clip-image", object_id: String(id), dirty: false,
      fields: { state: error ? "error" : dimensions ? "ready" : "loading", scale: original ? "original" : "fit" },
    });
    window.addEventListener("echo:context-request", provide);
    return () => window.removeEventListener("echo:context-request", provide);
  }, [id, error, dimensions, original]);

  return (
    <section className="e-imagen" aria-label={T(`Imagen de la copia ${id}`, `Image of copy ${id}`)}>
      {error ? <div role="alert"><p className="h-error">{error}</p><button type="button" className="h-btn h-btn-s" onClick={() => setRetry((value) => value + 1)}>{T("Reintentar", "Try again")}</button></div> : (
        <>
          {!dimensions && <p role="status"><span className="h-carga">{T("Cargando", "Loading")}</span></p>}
          {clip && <div tabIndex={0} role="region" aria-label={T("Imagen", "Image")}>
            <img key={key} src={`${api.imageUrl(id)}?preview=${retry}-${refreshRevision}`} alt={clip.label || clip.text || T(`Copia ${id}`, `Copy ${id}`)} className={original ? "e-real" : ""}
              onLoad={(event) => setPixels({ key, width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight })} onError={() => setError(T("No se pudo cargar la imagen guardada.", "The kept image could not be loaded."))} />
          </div>}
          {dimensions && <div className="e-paginas"><span className="h-sub num h-crece">{dimensions.width} × {dimensions.height}</span>
            <div className="h-seg"><button type="button" aria-pressed={!original} onClick={() => setOriginal(false)}>{T("Ajustar", "Fit")}</button><button type="button" aria-pressed={original} onClick={() => setOriginal(true)}>100 %</button></div></div>}
        </>
      )}
    </section>
  );
}
