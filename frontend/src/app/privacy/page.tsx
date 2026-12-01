import type { Metadata } from "next";
import Link from "next/link";

import { brand } from "@/config/brand";
import { legal } from "@/config/legal";
import { LegalPage } from "@/features/legal/LegalPage";

export const metadata: Metadata = { title: "Privacy Policy" };

const days = (count: string) => (count === "1" ? "1 day" : `${count} days`);

// DRAFT for the owner's review (PROJECT_STATUS.md). Written from what the app does today.
export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy Policy">
      <p>
        {brand.name} is a beta service run by {legal.operator} ({legal.country}). This page says
        what we collect, why, who else handles it, how long we keep it, and how to delete it. Contact:{" "}
        <a href={`mailto:${legal.contactEmail}`}>{legal.contactEmail}</a>.
      </p>

      <h2>Who can use the beta</h2>
      <p>
        You must be 18 or older. During the beta, {brand.name} is not offered to people in the
        European Economic Area, the United Kingdom or Switzerland, so do not sign up from there.
      </p>

      <h2>What we collect</h2>
      <ul>
        <li>
          <strong>Your account:</strong> your email address, your password stored only as an
          Argon2id hash (we never see or keep the password itself), when you signed up, and when you
          accepted these documents.
        </li>
        <li>
          <strong>What you create:</strong> workspaces, agents and their instructions, your
          conversations with agents (your messages and their answers), memory notes, documents you
          upload and the text taken from them, and your approvals of an agent&apos;s actions. When an
          agent uses a tool, we record which tool, how long it took and a fingerprint of what it was
          given, not the content itself; an action waiting for your approval keeps its details until
          you decide.
        </li>
        <li>
          <strong>Usage records:</strong> for each call to the AI model, the number of tokens, the
          estimated cost, the model and whether it worked; and for each answer, when it ran and
          whether it finished. These never contain the text of messages or documents.
        </li>
        <li>
          <strong>Technical data:</strong> your IP address, account id and request details in our
          server logs, and short-lived records (keyed on a scrambled form of your network address,
          email or account id) that limit repeated sign-ins, signups, messages, uploads and edits.
        </li>
        <li>
          <strong>In your browser:</strong> one cookie that keeps you signed in (no advertising or
          tracking cookies), and the id of the workspace you used last.
        </li>
      </ul>

      <h2>Why we use it</h2>
      <p>
        To run your account and your agents, keep the service secure (stopping password guessing
        and automated signups), keep AI costs within limits, and fix problems. We do not sell your
        data or show ads, and we do not train AI models on your content ourselves. During the beta,
        Google may use what is sent to it to improve its products: see below.
      </p>

      <h2>During the beta: Google&apos;s free tier</h2>
      <p>
        <strong>
          The beta uses the free tier of Google&apos;s Gemini API. On the free tier, Google may use
          your prompts and the answers to improve its products, and people at Google may read them.
          Do not enter personal or confidential information, yours or anyone else&apos;s, in
          messages, agent descriptions, memory notes or documents.
        </strong>{" "}
        Every place where you type says so too. We will update this policy, and tell signed-up
        users, before moving to Google&apos;s paid service.
      </p>

      <h2>Who else handles it</h2>
      <ul>
        <li>
          <strong>Google (Gemini API)</strong> generates the agents&apos; answers. When you send a
          message, Google receives it together with the agent&apos;s instructions, your memory
          notes for that agent, relevant excerpts from its documents, the results of tools it used,
          and recent messages of the conversation. When you use the agent builder, Google receives
          your description of the agent you want. During the beta we use Gemini&apos;s free tier:
          Google may use this content to improve its products, and people may review it (see
          above).
        </li>
        <li>
          <strong>Cloudflare (Turnstile)</strong> checks that a signup, or a sign-in after several
          failed tries, comes from a person. Its check loads when you open the signup page (or the
          sign-in page after failed tries), and Cloudflare receives your IP address and information
          about your browser.
        </li>
        <li>
          <strong>Vercel</strong> hosts the website, <strong>Railway</strong> runs our servers, and{" "}
          <strong>Neon</strong> hosts our database ({legal.databaseRegion}). They process data only
          to provide those services to us.
        </li>
      </ul>
      <p>
        These providers may process data in the United States and other countries. We share data
        with others only when the law requires it.
      </p>

      <h2>Who in a workspace sees what</h2>
      <p>
        Your conversations and memory notes are private to you, even in a shared workspace. Everyone
        in a workspace sees its agents and documents, and the email address and role of each
        member. Owners also see usage per member (counts and estimated cost, with each
        member&apos;s email), never the text of your conversations.
      </p>

      <h2>How long we keep it</h2>
      <ul>
        <li>Your account and content: until you delete them, or delete your account.</li>
        <li>
          Sign-in: you stay signed in for up to 14 days, or until you sign out. A record of each
          session (no content) stays until you delete your account.
        </li>
        <li>Records that limit repeated attempts: removed once they are a few hours old.</li>
        <li>Server logs: about {days(legal.logDays)}.</li>
        <li>
          Database backups: about {days(legal.backupDays)}, after which deleted data is gone from
          them too.
        </li>
        <li>
          Usage records: kept after you delete your account, so that we can account for what the
          service cost. They keep a random account id but not your email; once logs and backups
          from before the deletion have expired, nothing ties that id to you.
        </li>
      </ul>

      <h2>Deleting your data</h2>
      <p>
        You can delete your conversations and notes at any time; owners of a workspace can delete
        its agents and documents. You can delete your whole account on the{" "}
        <Link href="/account">Account</Link> page, unless you are the only owner of a workspace that
        has other members: make someone else an owner there, or delete that workspace, first.
        Deleting your account removes your conversations and notes everywhere, and every workspace
        that only you belong to, with its agents and documents. Agents and documents you added to a
        workspace shared with others stay with that workspace. For anything else, including a copy of your data, write to{" "}
        <a href={`mailto:${legal.contactEmail}`}>{legal.contactEmail}</a>.
      </p>

      <h2>Security</h2>
      <p>
        Data travels over HTTPS, passwords are hashed, and access to each workspace is checked on
        every request. No service is perfectly secure: please do not upload information you could
        not afford to have exposed, such as health or financial records, or other people&apos;s
        personal data without their permission.
      </p>

      <h2>Changes</h2>
      <p>
        If this policy changes, we will update the date above and let signed-up users know before
        the change applies.
      </p>

      <p>
        See also the <Link href="/terms">Terms of Use</Link>.
      </p>
    </LegalPage>
  );
}
