import type { Metadata } from "next";

import { AuthForm } from "@/features/auth/AuthForm";
import { AuthFrame } from "@/components/AuthFrame";

export const metadata: Metadata = { title: "Sign in" };

export default function LoginPage() {
  return (
    <AuthFrame>
      <AuthForm mode="login" />
    </AuthFrame>
  );
}
