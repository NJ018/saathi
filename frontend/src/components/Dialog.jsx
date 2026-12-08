import { useEffect, useId, useRef } from "react";
import { Icon } from "./Ui";
export default function Dialog({ title, onClose, children, className = "" }) {
  const dialog = useRef(null);
  const titleId = useId();
  useEffect(() => { const node = dialog.current; node.showModal(); return () => node.close(); }, []);
  return <dialog className={`app-dialog ${className}`} ref={dialog} onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === dialog.current) onClose(); }} aria-labelledby={titleId}><button className="icon-button dialog-close" aria-label="Close dialog" onClick={onClose}><Icon name="close"/></button><h2 id={titleId}>{title}</h2>{children}</dialog>;
}
