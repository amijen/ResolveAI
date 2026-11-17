const base = { width: 18, height: 18, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true } as const;

export const TicketIcon = () => (
  <svg {...base}><path d="M3 9a2 2 0 0 0 0 6v3a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-3a2 2 0 0 1 0-6V6a1 1 0 0 0-1-1H4a1 1 0 0 0-1 1z" /><path d="M13 5v2M13 11v2M13 17v2" /></svg>
);
export const SendIcon = () => (<svg {...base}><path d="M22 2 11 13M22 2l-7 20-4-9-9-4z" /></svg>);
export const PlusIcon = () => (<svg {...base}><path d="M12 5v14M5 12h14" /></svg>);
export const MenuIcon = () => (<svg {...base}><path d="M3 6h18M3 12h18M3 18h18" /></svg>);
export const SunMoonIcon = () => (<svg {...base}><circle cx="12" cy="12" r="9" /><path d="M12 3v18" /><path d="M12 3a9 9 0 0 1 0 18z" fill="currentColor" /></svg>);
export const LogoutIcon = () => (<svg {...base}><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9" /></svg>);
export const CloseIcon = () => (<svg {...base}><path d="M18 6 6 18M6 6l12 12" /></svg>);
