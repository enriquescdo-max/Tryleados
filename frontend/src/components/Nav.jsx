import { NavLink } from "react-router-dom";

// Stripe live account hasn't finished business verification — only a
// test-mode checkout exists. Paste the live payment link here when ready;
// the Pay now button stays hidden while this is empty.
const STRIPE_PAYMENT_LINK = "";
const CALENDLY_URL = "https://calendly.com/enriquescdo-1/30min";

export default function Nav() {
  const base = "px-3 py-2 text-sm font-medium rounded-lg transition-all whitespace-nowrap shrink-0";
  const active = `${base} bg-[#E05A1A] text-white`;
  const inactive = `${base} text-[#6B6B6B] hover:text-[#1A1A1A] hover:bg-gray-100`;

  return (
    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 px-4 py-2 bg-white border-b border-gray-100 sticky top-0 z-50 sm:px-6">
      <div className="flex items-center gap-2 mr-auto">
        <div style={{ width:22, height:22, background:"#E05A1A", borderRadius:5, display:"flex", alignItems:"center", justifyContent:"center" }}>
          <span style={{ fontFamily:"'IBM Plex Mono',monospace", fontSize:11, fontWeight:700, color:"#fff" }}>L</span>
        </div>
        <span className="font-semibold text-sm text-[#1A1A1A] tracking-tight">LeadOS</span>
      </div>

      <nav className="flex flex-wrap items-center gap-1">
        <NavLink to="/"          end className={({ isActive }) => isActive ? active : inactive}>Feed</NavLink>
        <NavLink to="/leads"         className={({ isActive }) => isActive ? active : inactive}>Lead Browser</NavLink>
        <NavLink to="/scorer"        className={({ isActive }) => isActive ? active : inactive}>Carrier Scorer</NavLink>
        <NavLink to="/campaigns"     className={({ isActive }) => isActive ? active : inactive}>Campaigns</NavLink>
        <NavLink to="/content-engine"  className={({ isActive }) => isActive ? active : inactive}>⚡ Content</NavLink>
        <NavLink to="/leadscout"       className={({ isActive }) => isActive ? active : inactive}>🔍 LeadScout</NavLink>
        <NavLink to="/callbacks"       className={({ isActive }) => isActive ? active : inactive}>Callbacks</NavLink>
        <NavLink to="/metrics"         className={({ isActive }) => isActive ? active : inactive}>Metrics</NavLink>
        <NavLink to="/addons"          className={({ isActive }) => isActive ? active : inactive}>Add-ons</NavLink>
      </nav>

      <div className="flex flex-wrap items-center gap-2">
        {STRIPE_PAYMENT_LINK && (
          <a
            href={STRIPE_PAYMENT_LINK}
            target="_blank"
            rel="noopener noreferrer"
            className="px-3 py-2 text-xs font-medium text-[#6B6B6B] hover:text-[#1A1A1A] transition-all"
          >
            Pay now →
          </a>
        )}
        <NavLink
          to="/quote"
          className="px-3 py-2 text-sm font-semibold rounded-lg bg-[#00A86B] text-white hover:bg-[#009960] transition-all whitespace-nowrap shrink-0"
        >
          Get a Quote
        </NavLink>
        <a
          href={CALENDLY_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="px-3 py-2 text-sm font-medium rounded-lg border border-gray-200 text-[#1A1A1A] hover:bg-gray-50 transition-all whitespace-nowrap shrink-0"
        >
          Book a Demo →
        </a>
      </div>
    </div>
  );
}
