export default function MessageBubble({ message }) {
  const { from, text, audio, crisis } = message;

  if (from === "system") {
    return <p className="notice">{text}</p>;
  }

  return (
    <div className={`bubble ${from} ${crisis ? "crisis" : ""}`}>
      {audio ? (
        <>
          <audio controls src={`data:audio/mpeg;base64,${audio}`} />
          <details>
            <summary>show text</summary>
            {text}
          </details>
        </>
      ) : (
        text
      )}
    </div>
  );
}
