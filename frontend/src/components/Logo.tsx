export default function Logo() {
  return (
    <svg className="logo-mark" viewBox="0 0 32 32" aria-hidden="true">
      <defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#c6f0de" /><stop offset="1" stopColor="#5fc59b" /></linearGradient></defs>
      <rect width="32" height="32" rx="9" fill="url(#lg)" />
      <path d="M8 17.2 24 8.5l-4.6 15-3.4-5.6z" fill="#0b2a1f" />
      <path d="m16 17.9 8-9.4" stroke="#c6f0de" strokeWidth="1.3" strokeLinecap="round" />
    </svg>
  );
}
