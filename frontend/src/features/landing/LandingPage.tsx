import { Navigate } from 'react-router'
import { useToken } from '@/app/auth'

/** Until the public start page is built, visitors go straight to where the product begins. */
export default function LandingPage() {
  return <Navigate to={useToken() ? '/dashboard' : '/sign-in'} replace />
}
