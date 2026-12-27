// Priority colours shared by the Alerts list and the Dashboard Latest Alert (spec §9.5: High red,
// Medium orange, Low blue), so the same alert looks the same on both screens.
export const PRIORITY_TINT = {
  High: { bg: "bg-[#fde3e1]", ring: "ring-[#f6c6c2]", stripe: "bg-[#e0342b]", pill: "bg-[#f8c5c1] text-[#b3261e]", icon: "text-[#e0342b]" },
  Medium: { bg: "bg-[#ffe6cf]", ring: "ring-[#f9d3ad]", stripe: "bg-[#f5a01f]", pill: "bg-[#fbd38f] text-[#8a5300]", icon: "text-[#f5a01f]" },
  Low: { bg: "bg-[#dfeafc]", ring: "ring-[#c3d7f7]", stripe: "bg-[#2f7df0]", pill: "bg-[#c3d7f7] text-[#1b4fa8]", icon: "text-[#2f7df0]" },
};
