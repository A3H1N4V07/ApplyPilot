import { AccountPage } from "../components/PageHeader";
import ResumeCard from "../components/ResumeCard";

export default function ResumePage() {
  return <AccountPage title="Résumé" description="Upload it once. Every agent reads from it, and the original file is attached to applications and emails.">
    <ResumeCard />
  </AccountPage>;
}
