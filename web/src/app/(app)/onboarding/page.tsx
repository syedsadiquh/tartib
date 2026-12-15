import { OnboardingScreen } from "@/features/onboarding";

/** First-run onboarding (WEB-27) — routed to by the auth gate until done. */
export default function Page() {
  return <OnboardingScreen />;
}
