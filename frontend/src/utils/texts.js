// UI texts exactly as written in the specification (spec §1 rule 8). Constants only.

export const UNDER_DEVELOPMENT = "This feature is under development.";
export const CANNOT_CONNECT = "Cannot connect to the server. Please try again.";

export const LOGIN = {
  emailPlaceholder: "Email Address",
  passwordPlaceholder: "Password",
  rememberMe: "Remember Me",
  forgotPassword: "Forgot Password?",
  button: "Login",
  noAccount: "Don't have an account?",
  register: "Register",
  tagline: ["Monitor", "Detect", "Protect"],
  emailRequired: "Email is required.",
  passwordRequired: "Password is required.",
  emailInvalid: "Please enter a valid email address.",
  invalidCredentials: "Invalid email or password.",
};

export const LOGOUT = {
  question: "Are you sure you want to log out?",
  ok: "OK",
  cancel: "Cancel",
};

export const TOP_BAR = {
  about: "About",
  help: "Help",
};

export const PRIORITY_LABEL = {
  High: "High Priority",
  Medium: "Medium Priority",
  Low: "Low Priority",
};

export const DASHBOARD = {
  systemStatus: "System Status",
  todayProduction: "Today's Production",
  expected: "Expected",
  actual: "Actual",
  todayLoss: "Today's Production Performance",
  financialLoss: "Financial Loss",
  monthlySummary: "Monthly Summary",
  monthlyProduction: "Monthly Production",
  monthlyLoss: "Monthly Financial Loss",
  latestAlert: "Latest Alert",
  viewDetails: "View Details",
  noAlerts: "No active alerts.",
  distribution: "Panel Condition Distribution",
  totalTrainingImages: "Total Training Images",
  noInspectionData: "No inspection data available yet.",
  toggleSidebar: "Hide or show the sidebar",
};

export const ENERGY = {
  expectedEnergy: "Expected Energy",
  actualEnergy: "Actual Energy",
  difference: "Difference",
  lowerThanExpected: "lower than expected",
  higherThanExpected: "higher than expected",
  chartTitle: "Last 7 Days Comparison",
  expected: "Expected",
  actual: "Actual",
  axisLabel: "Energy (kWh)",
  noData: "No energy data available yet.",
  // Session 16: today so far, the same values as the Dashboard (the 7-day totals are the closed days)
  todaySoFar: "Today so far",
  bannerTitle: {
    Normal: "Performance is within normal range",
    Warning: "Performance is below the expected range",
    Critical: "Critical performance drop detected",
  },
};

/** Second line of the Energy Monitoring banner (spec §9.3). */
export function bannerDetail(direction, pctText) {
  if (direction === "lower") return `Actual production is ${pctText} lower than expected.`;
  if (direction === "higher") return `Actual production is ${pctText} higher than expected.`;
  return "Actual production is in line with expected.";
}

export const ALERTS = {
  activeAlerts: (n) => `${n} Active ${n === 1 ? "Alert" : "Alerts"}`,
  recommendation: "Recommendation:",
  empty: "No alerts at the moment.",
  loadFailed: "Failed to load alerts.",
  confirmDelete: "Are you sure you want to remove this alert?",
  yes: "Yes",
  cancel: "Cancel",
  deleteFailed: "Failed to remove the alert. Please try again.",
  deleteLabel: "Remove alert",
};

// Mirrors upload_max_mb in config/config.yaml; the server enforces the configured limit itself.
export const UPLOAD_MAX_MB = 10;

export const INSPECTION = {
  takePhoto: "Take Photo",
  chooseGallery: "Choose from Gallery",
  noImage: "No image selected",
  replace: "Replace",
  delete: "Delete",
  analyze: "Analyze Image",
  analyzingTitle: "Analyzing Image...",
  analyzingText: "Please wait while our AI model processes the image",
  classification: "Classification",
  confidence: "Confidence Score",
  recommendation: "Recommendation:",
  analyzeAnother: "Analyze Another Image",
  invalidFile: `Please select a valid image file (JPG, PNG or WEBP, up to ${UPLOAD_MAX_MB} MB).`,
  failed: "Analysis failed. Please try again.",
  previewAlt: "Selected solar panel photo",
  resultAlt: "Analysed solar panel photo",
  // Session 14: photo assessment (the notes and energy texts themselves come from the backend)
  notAPanel: "No solar panel could be recognised in this photo. Please upload a clear photo of the panel surface.",
  affectedTitle: "Affected Area",
  ofSurface: "of the panel surface",
  notEstimated: "Not estimated",
  uncertainTitle: "Uncertain Result",
  mostLikely: "Most likely condition:",
  // Session 15: result card order (damage percentage first, then the confidence) and the fault confirmation.
  // The fixed damage descriptions come from the backend (DAMAGE_DESCRIPTIONS) so that they exist in one place.
  damageTitle: "Damage Percentage",
  estimate: "Estimate",
  confirmFault: "Confirm Fault (Panel Stopped)",
  confirmFaultMessage:
    "Confirm only if the fault was verified independently (not by this photo) and the panel has stopped producing energy. Its expected energy will be 0 kWh.",
  confirmYes: "Confirm",
  confirmCancel: "Cancel",
  faultConfirmed: "Fault confirmed: panel stopped",
  confirmFailed: "The fault could not be confirmed. Please try again.",
  // Session 16: every analysis belongs to one panel of the system.
  panelLabel: "Panel",
  panelName: (n) => `Panel ${n}`,
  panelInvalid: (count) => `Choose a panel number from 1 to ${count}.`,
};

export const SETTINGS = {
  systemTitle: "Solar System Settings",
  systemSubtitle: "Configure your solar system details",
  panels: "Number of Solar Panels",
  increase: "Increase number of solar panels",
  decrease: "Decrease number of solar panels",
  capacity: "System Capacity (kWp)",
  location: "Geographic Location",
  tariff: "Electricity Tariff Type",
  save: "Save Changes",
  saving: "Saving...",
  saved: "Settings saved successfully. Expected energy was restored to the original baseline.",
  saveFailed: "Failed to save settings. Please try again.",
  accountTitle: "Account Settings",
  accountSubtitle: "Update your personal information and password",
  changePhoto: "Change Photo",
  name: "Name",
  email: "Email",
  phone: "Phone Number",
  currentPassword: "Current Password",
  newPassword: "New Password",
  confirmPassword: "Confirm New Password",
  changePassword: "Change Password",
  cancelPhoto: "Cancel",
  photoInput: "Choose a profile photo",
  phoneInvalid: "Please enter a valid phone number.",
  accountSaved: "Account updated successfully.",
  accountSaveFailed: "Failed to update account. Please try again.",
  // Session 12 (spec §9.7). The password messages come from the server, which checks every rule.
  nameRequired: "Name is required.",
  passwordChanged: "Password changed successfully.",
  passwordChangeFailed: "Failed to change password. Please try again.",
  passwordIncorrect: "Current password is incorrect.",
  passwordTooShort: (n) => `New password must be at least ${n} characters.`, // n = min_password_length (config)
  passwordsDoNotMatch: "New passwords do not match.",
  // Same wording as the server (A8); the limit comes from config.yaml avatar_max_mb through the API.
  invalidPhoto: (maxMb) => `Please select a valid image file (JPG, PNG or WEBP, up to ${maxMb} MB).`,
};

export const REPORTS = {
  downloadPdf: "Download PDF",
  noDownload: "No report is available to download for this period.",
  reportPeriod: "Report Period:",
  last30: "Last 30 Days",
  last60: "Last 60 Days",
  last90: "Last 90 Days",
  custom: "Custom Period",
  from: "From",
  to: "To",
  generate: "Generate Report",
  generating: "Generating Report...",
  failed: "Failed to generate the report. Please try again.",
  noData: "No data available for the selected period",
  energyTitle: "Energy Production",
  expected: "Expected Energy",
  actual: "Actual Energy",
  difference: "Difference",
  analysisTitle: "Analysis Results",
  anomalyTitle: "Anomaly Detection",
  totalCases: "Total Detected Cases",
  averageDrop: "Average Performance Drop",
  systemStatus: "System Status",
  imageTitle: "Image Classification",
  lossesTitle: "Losses & Recommendations",
  financialLoss: "Financial Loss",
  diagnosis: "Most Frequent Diagnosis",
  recommendation: "Recommendation",
  openCalendar: "Open calendar",
  datesRequired: "Please select both From Date and To Date.",
  dateInvalid: "Please enter valid dates.",
  fromBeforeTo: "From Date must be earlier than To Date.",
  futureDates: "Future dates are not allowed. Please select a valid date range.",
  pdfFailed: "Failed to generate the PDF. Please try again.",
  expired: "This report has expired. Please generate it again.",
  downloading: "Preparing PDF...",
};

// Session 14: the Dashboard System Status card shows the weather at the panel location (display only; the weather
// never changes energy values). Historical records are never presented as current weather.
export const WEATHER = {
  unavailable: "Weather information unavailable",
  current: "Current weather",
  saved: "Last saved weather",
  savedHint: "weather service unreachable",
  historical: "Historical record",
  notCurrent: "not current weather",
};
