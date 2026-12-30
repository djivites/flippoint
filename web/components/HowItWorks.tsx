const STEPS = [
  ["Repeat it", "AI writes one test from the report. It must fail the same way three times on the reporter's setup, or it is thrown out."],
  ["Flip it", "Starting from the setup that works, FlipPoint changes one thing at a time until the test fails."],
  ["Flip it back", "Undoing that one change on the reporter's setup must make the test pass. Only then is it called the switch."],
];

export default function HowItWorks() {
  return (
    <section className="how" aria-labelledby="how-title">
      <h2 id="how-title">How it gets proof</h2>
      <ol>
        {STEPS.map(([title, text], index) => (
          <li key={title}>
            <span className="number">{index + 1}</span>
            <h3>{title}</h3>
            <p>{text}</p>
          </li>
        ))}
      </ol>
      <p className="hint">The AI never decides the verdict. Test results do.</p>
    </section>
  );
}
