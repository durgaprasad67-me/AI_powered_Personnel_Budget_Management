/**
 * FinSight AI - Client-side Input Validation & Password Metrics
 * Mirrors backend Step 3 rules in app/schemas/users.py
 */
(function (global) {
  "use strict";

  const RESERVED_USERNAMES = new Set([
    "admin",
    "root",
    "support",
    "finsight",
    "api",
    "null",
    "system"
  ]);

  const TOP_100_COMMON_PASSWORDS = new Set([
    "123456", "password", "12345678", "qwerty", "123456789", "12345", "1234", "111111",
    "1234567", "dragon", "welcome", "123123", "baseball", "football", "monkey", "letmein",
    "shadow", "master", "sunshine", "princess", "starwars", "secret", "trustno1", "admin",
    "p@ssword", "password123", "iloveyou", "superman", "killer", "matrix", "michael", "charlie",
    "jordan", "donald", "london", "chelsea", "ashley", "hockey", "soccer", "rookie",
    "ninja", "pepper", "freedom", "hunter", "harley", "barbie", "cheese", "summer",
    "thomas", "walter", "bailey", "orange", "william", "corvette", "yellow", "ferrari",
    "peanut", "bubbles", "access", "cougar", "silver", "dagger", "monster", "batman",
    "spiderman", "thunder", "cookie", "buster", "bullet", "wizard", "diamond", "phantom",
    "falcon", "guitar", "testing", "welcome1", "security", "pass1234", "1234pass", "master12",
    "shadow12", "qwerty123", "p@ssw0rd", "p@ssw0rd1", "password1", "password12", "password!",
    "admin123", "root123", "system123", "iloveyou1", "login123", "qwertyuiop", "trustno1!",
    "dragon123", "monkey123", "superman1"
  ]);

  const EMAIL_REGEX = /^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+$/;
  const SPECIAL_CHAR_REGEX = /[!@#$%^&*(),.?":{}|<>\-_+=[\]\\;'/`~]/;

  /**
   * Check for 4+ consecutive ascending or descending digits or letters (e.g. 1234, 4321, abcd, dcba).
   */
  function hasSequentialChars(s, minLength = 4) {
    if (!s || s.length < minLength) return false;
    const lower = s.toLowerCase();
    for (let i = 0; i <= lower.length - minLength; i++) {
      const windowStr = lower.substring(i, i + minLength);
      let isAllDigits = /^\d+$/.test(windowStr);
      let isAllLetters = /^[a-z]+$/.test(windowStr);

      if (isAllDigits || isAllLetters) {
        let isAscending = true;
        let isDescending = true;
        for (let j = 0; j < minLength - 1; j++) {
          const diff = windowStr.charCodeAt(j + 1) - windowStr.charCodeAt(j);
          if (diff !== 1) isAscending = false;
          if (diff !== -1) isDescending = false;
        }
        if (isAscending || isDescending) {
          return true;
        }
      }
    }
    return false;
  }

  /**
   * Check for 4+ repeated identical characters (e.g. aaaa, 1111).
   */
  function hasRepeatedChars(s, maxAllowed = 3) {
    if (!s || s.length <= maxAllowed) return false;
    const pattern = new RegExp("(.)\\1{" + maxAllowed + ",}");
    return pattern.test(s);
  }

  /**
   * Validate Username
   */
  function validateUsername(username) {
    const u = (username || "").trim();
    if (!u) {
      return { valid: false, error: "Username is required." };
    }
    if (u.length < 3 || u.length > 20) {
      return { valid: false, error: "Username must be between 3 and 20 characters." };
    }
    if (!/^[a-zA-Z]/.test(u)) {
      return { valid: false, error: "Username must start with a letter." };
    }
    if (/\s/.test(u)) {
      return { valid: false, error: "Username cannot contain spaces." };
    }
    if (u.includes("@")) {
      return { valid: false, error: "Username cannot contain '@'." };
    }
    if (!/^[a-zA-Z0-9_.]+$/.test(u)) {
      return { valid: false, error: "Username can only contain letters, numbers, underscores, and periods." };
    }
    if (u.includes("..") || u.includes("__")) {
      return { valid: false, error: "Username cannot contain consecutive dots or underscores." };
    }
    if (u.endsWith(".") || u.endsWith("_")) {
      return { valid: false, error: "Username cannot end with a period or underscore." };
    }
    if (RESERVED_USERNAMES.has(u.toLowerCase())) {
      return { valid: false, error: `Username '${u}' is reserved.` };
    }
    return { valid: true, error: null };
  }

  /**
   * Validate Email Address
   */
  function validateEmail(email) {
    const e = (email || "").trim().toLowerCase();
    if (!e) {
      return { valid: false, error: "Email address is required." };
    }
    if (!EMAIL_REGEX.test(e)) {
      return { valid: false, error: "Please enter a valid email address." };
    }
    if (e.length > 254) {
      return { valid: false, error: "Email cannot exceed 254 characters." };
    }
    return { valid: true, error: null };
  }

  /**
   * Validate Password against all rules & calculate strength score
   */
  function validatePassword(password, username = "", email = "") {
    const p = password || "";
    const rules = {
      length: p.length >= 8 && p.length <= 64,
      upper: /[A-Z]/.test(p),
      lower: /[a-z]/.test(p),
      number: /[0-9]/.test(p),
      special: SPECIAL_CHAR_REGEX.test(p)
    };

    let error = null;

    if (!p) {
      error = "Password is required.";
    } else if (p.length < 8 || p.length > 64) {
      error = "Password must be between 8 and 64 characters.";
    } else if (/\s/.test(p)) {
      error = "Password cannot contain spaces.";
    } else if (TOP_100_COMMON_PASSWORDS.has(p.toLowerCase())) {
      error = "Password is too common. Please choose a stronger password.";
    } else if (!rules.upper) {
      error = "Password must contain at least one uppercase letter.";
    } else if (!rules.lower) {
      error = "Password must contain at least one lowercase letter.";
    } else if (!rules.number) {
      error = "Password must contain at least one digit.";
    } else if (!rules.special) {
      error = "Password must contain at least one special character.";
    } else if (username && username.trim().length >= 3 && p.toLowerCase().includes(username.trim().toLowerCase())) {
      error = "Password must not contain your username.";
    } else if (email && email.includes("@")) {
      const localPart = email.split("@")[0].toLowerCase().trim();
      if (localPart.length >= 3 && p.toLowerCase().includes(localPart)) {
        error = "Password must not contain your email username.";
      }
    }

    if (!error) {
      if (hasRepeatedChars(p, 3)) {
        error = "Password cannot contain 4 or more repeated characters.";
      } else if (hasSequentialChars(p, 4)) {
        error = "Password cannot contain sequential characters (e.g. 1234, abcd).";
      }
    }

    // Calculate strength score (0 to 4)
    let passedCount = 0;
    if (rules.length) passedCount++;
    if (rules.upper) passedCount++;
    if (rules.lower) passedCount++;
    if (rules.number) passedCount++;
    if (rules.special) passedCount++;

    let score = 0;
    let label = "None";
    if (p.length === 0) {
      score = 0;
      label = "None";
    } else if (passedCount <= 2 || p.length < 8) {
      score = 1;
      label = "Weak";
    } else if (passedCount === 3 || passedCount === 4) {
      score = 2;
      label = "Fair";
    } else if (passedCount === 5 && !error) {
      if (p.length >= 12) {
        score = 4;
        label = "Strong";
      } else {
        score = 3;
        label = "Good";
      }
    } else {
      score = 2;
      label = "Fair";
    }

    return {
      valid: error === null,
      error,
      rules,
      score,
      label
    };
  }

  /**
   * Validate Confirm Password
   */
  function validateConfirmPassword(confirmPassword, password) {
    if (!confirmPassword) {
      return { valid: false, error: "Please confirm your password." };
    }
    if (confirmPassword !== password) {
      return { valid: false, error: "Passwords do not match." };
    }
    return { valid: true, error: null };
  }

  // Export module to global scope
  const FinSightValidators = {
    validateUsername,
    validateEmail,
    validatePassword,
    validateConfirmPassword,
    hasSequentialChars,
    hasRepeatedChars,
    RESERVED_USERNAMES,
    TOP_100_COMMON_PASSWORDS
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = FinSightValidators;
  } else {
    global.FinSightValidators = FinSightValidators;
  }
})(typeof window !== "undefined" ? window : this);
