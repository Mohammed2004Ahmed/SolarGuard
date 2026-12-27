/** White card with soft rounded corners (spec §8 visual identity). */
export default function Card({ className = "", children, ...rest }) {
  return (
    <section
      className={`rounded-[22px] bg-white shadow-[0_6px_20px_rgba(20,40,75,0.08)] ring-1 ring-slate-200/60 ${className}`}
      {...rest}
    >
      {children}
    </section>
  );
}

/** Small message shown inside one card when only that card failed (spec §9.2 isolation). */
export function CardMessage({ children, className = "" }) {
  return <p className={`text-[14px] text-slate-500 ${className}`}>{children}</p>;
}
