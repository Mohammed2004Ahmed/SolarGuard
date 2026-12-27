// One place for the six internal pages: route, sidebar label (order of spec §8) and the header
// title and description of spec §9.2–§9.7.
export const PAGES = {
  dashboard: {
    path: "/dashboard",
    label: "Dashboard",
    title: "Dashboard",
    description: "Real-Time Monitoring & Insights",
  },
  energy: {
    path: "/energy-monitoring",
    label: "Energy Monitoring",
    title: "Energy Monitoring",
    description: "Track and compare solar energy production",
  },
  inspection: {
    path: "/panel-inspection",
    label: "Panel Inspection",
    title: "Panel Inspection",
    description: "Upload a photo of your solar panel and let AI analyze its condition",
  },
  alerts: {
    path: "/alerts",
    label: "Alerts",
    title: "Alerts",
    description: "Stay informed about any issues with your solar panels",
  },
  reports: {
    path: "/reports",
    label: "Reports",
    title: "Reports",
    description: "View and analyze your solar system performance and insights",
  },
  settings: {
    path: "/settings",
    label: "Settings",
    title: "Settings",
    description: "Manage your account and solar system preferences",
  },
};

// Sidebar order: Dashboard, Energy Monitoring, Panel Inspection, Alerts, Reports | divider | Settings, Logout.
export const MAIN_NAV = ["dashboard", "energy", "inspection", "alerts", "reports"];
export const SECONDARY_NAV = ["settings"];
