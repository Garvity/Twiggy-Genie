export const PASSWORD_MIN_LENGTH = 8;
export const PASSWORD_MAX_LENGTH = 64;

export interface PasswordRuleResult {
  id: "length" | "uppercase" | "lowercase" | "number" | "special";
  label: string;
  passed: boolean;
}

export interface PasswordEvaluation {
  valid: boolean;
  checks: PasswordRuleResult[];
  errors: string[];
}

const UPPERCASE_RE = /[A-Z]/;
const LOWERCASE_RE = /[a-z]/;
const NUMBER_RE = /[0-9]/;
const SPECIAL_RE = /[^A-Za-z0-9\s]/;

export function evaluatePassword(password: string): PasswordEvaluation {
  const checks: PasswordRuleResult[] = [
    {
      id: "length",
      label: `${PASSWORD_MIN_LENGTH}–${PASSWORD_MAX_LENGTH} characters`,
      passed: password.length >= PASSWORD_MIN_LENGTH && password.length <= PASSWORD_MAX_LENGTH,
    },
    {
      id: "uppercase",
      label: "At least 1 uppercase letter (A–Z)",
      passed: UPPERCASE_RE.test(password),
    },
    {
      id: "lowercase",
      label: "At least 1 lowercase letter (a–z)",
      passed: LOWERCASE_RE.test(password),
    },
    {
      id: "number",
      label: "At least 1 number (0–9)",
      passed: NUMBER_RE.test(password),
    },
    {
      id: "special",
      label: "At least 1 special character (!@#$%...)",
      passed: SPECIAL_RE.test(password),
    },
  ];
  const errors = checks.filter((c) => !c.passed).map((c) => c.label);
  return { valid: errors.length === 0, checks, errors };
}

export function validateNewPassword(password: string): string | null {
  const result = evaluatePassword(password);
  if (result.valid) return null;
  if (password.length > PASSWORD_MAX_LENGTH) {
    return `Password must be at most ${PASSWORD_MAX_LENGTH} characters.`;
  }
  return `Password needs: ${result.errors.join(", ")}.`;
}
