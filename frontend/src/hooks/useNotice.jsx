import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { Info } from "lucide-react";

// A short, self-dismissing message (used for "This feature is under development."). It only shows
// the text: no navigation, no other function (spec §8, §9.1).
const NoticeContext = createContext(() => {});
const DISPLAY_MS = 3000;

export function NoticeProvider({ children }) {
  const [message, setMessage] = useState(null);
  const timer = useRef(null);

  const notify = useCallback((text) => {
    clearTimeout(timer.current);
    setMessage({ text, id: Date.now() });
    timer.current = setTimeout(() => setMessage(null), DISPLAY_MS);
  }, []);

  useEffect(() => () => clearTimeout(timer.current), []);

  return (
    <NoticeContext.Provider value={notify}>
      {children}
      {message && (
        <div
          key={message.id}
          role="status"
          className="fixed left-1/2 top-6 z-[100] flex -translate-x-1/2 items-center gap-3 rounded-xl border border-blue-100 bg-white px-5 py-3.5 text-[15px] font-medium text-ink shadow-[0_10px_30px_rgba(20,40,75,0.18)]"
        >
          <Info className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
          {message.text}
        </div>
      )}
    </NoticeContext.Provider>
  );
}

export function useNotice() {
  return useContext(NoticeContext);
}
