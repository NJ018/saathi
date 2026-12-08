export default function GameLayout({ pageRef, children }) {
  return <main className="screen-page play-page" ref={pageRef} tabIndex={-1}>
    <div className="screen-content play-content">{children}</div>
  </main>;
}
