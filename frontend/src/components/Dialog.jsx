import { useEffect, useRef } from "react";
import { Icon } from "./Ui";
export default function Dialog({ title, onClose, children }) {
  const dialog = useRef(null);
  useEffect(() => { const node = dialog.current; node.showModal(); return () => node.close(); }, []);
  return <dialog className="app-dialog" ref={dialog} onCancel={event => { event.preventDefault(); onClose(); }} onClick={event => { if (event.target === dialog.current) onClose(); }} aria-labelledby="dialog-title"><button className="icon-button dialog-close" aria-label="Close dialog" onClick={onClose}><Icon name="close"/></button><h2 id="dialog-title">{title}</h2>{children}</dialog>;
}
