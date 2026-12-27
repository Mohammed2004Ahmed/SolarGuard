import { Navigate } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.jsx";

/** Any internal route without a valid session redirects to Login (spec §8). */
export default function RequireAuth({ children }) {
  const { isAuthenticated } = useAuth();
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return children;
}
