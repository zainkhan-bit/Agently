import type { Metadata } from "next";

import { AuthForm } from "@/features/auth/AuthForm";
import { AuthFrame } from "@/components/AuthFrame";

export const metadata: Metadata = { title: "Create account" };

export default function RegisterPage() {
  return (
    <AuthFrame>
      <AuthForm mode="register" />
    </AuthFrame>
  );
}
