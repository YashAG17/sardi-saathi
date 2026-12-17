// Sign-in for both modes:
//  - 'cognito': real Amazon Cognito user pool (email + password, email verification code)
//  - 'local'  : the laptop dev server's fake sign-in with demo accounts (no AWS needed)
import {
  AuthenticationDetails, CognitoUser, CognitoUserAttribute, CognitoUserPool,
} from 'amazon-cognito-identity-js';
import { config } from './config';

const LOCAL_KEY = 'sardi.local.token';
let pool;
function userPool() {
  if (!pool) pool = new CognitoUserPool({ UserPoolId: config.userPoolId, ClientId: config.userPoolClientId });
  return pool;
}

function friendly(err) {
  const map = {
    UserNotConfirmedException: 'Please verify your email first. We sent you a code.',
    NotAuthorizedException: 'Wrong email or password.',
    UsernameExistsException: 'An account with this email already exists. Try signing in.',
    CodeMismatchException: 'That code is not right. Check your email and try again.',
    ExpiredCodeException: 'That code has expired. Ask for a new one.',
    InvalidPasswordException: 'Password needs at least 8 characters with a number and a lowercase letter.',
    LimitExceededException: 'Too many attempts. Please wait a few minutes.',
  };
  const e = new Error(map[err?.code || err?.name] || err?.message || 'Something went wrong');
  e.code = err?.code || err?.name;
  return e;
}

async function localPost(path, body) {
  const res = await fetch(config.apiUrl + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || 'Error ' + res.status);
  return data;
}

export async function signUp(email, password) {
  if (config.mode === 'local') {
    const { token } = await localPost('/dev/signup', { email, password });
    localStorage.setItem(LOCAL_KEY, token);
    return { needsCode: false };
  }
  return new Promise((resolve, reject) => {
    userPool().signUp(email, password, [new CognitoUserAttribute({ Name: 'email', Value: email })], null,
      (err) => (err ? reject(friendly(err)) : resolve({ needsCode: true })));
  });
}

export function confirmSignUp(email, code) {
  return new Promise((resolve, reject) => {
    new CognitoUser({ Username: email, Pool: userPool() })
      .confirmRegistration(code.trim(), true, (err) => (err ? reject(friendly(err)) : resolve()));
  });
}

export function resendCode(email) {
  return new Promise((resolve, reject) => {
    new CognitoUser({ Username: email, Pool: userPool() })
      .resendConfirmationCode((err) => (err ? reject(friendly(err)) : resolve()));
  });
}

export async function signIn(email, password) {
  if (config.mode === 'local') {
    const { token } = await localPost('/dev/login', { email, password });
    localStorage.setItem(LOCAL_KEY, token);
    return;
  }
  const user = new CognitoUser({ Username: email, Pool: userPool() });
  return new Promise((resolve, reject) => {
    user.authenticateUser(new AuthenticationDetails({ Username: email, Password: password }), {
      onSuccess: () => resolve(),
      onFailure: (err) => reject(friendly(err)),
    });
  });
}

export function forgotPassword(email) {
  return new Promise((resolve, reject) => {
    new CognitoUser({ Username: email, Pool: userPool() })
      .forgotPassword({ onSuccess: resolve, onFailure: (e) => reject(friendly(e)), inputVerificationCode: resolve });
  });
}

export function confirmPassword(email, code, password) {
  return new Promise((resolve, reject) => {
    new CognitoUser({ Username: email, Pool: userPool() })
      .confirmPassword(code.trim(), password, { onSuccess: resolve, onFailure: (e) => reject(friendly(e)) });
  });
}

/** Returns a fresh ID token, or null if nobody is signed in. Refreshes expired sessions. */
export function getToken() {
  if (config.mode === 'local') return Promise.resolve(localStorage.getItem(LOCAL_KEY));
  const user = userPool().getCurrentUser();
  if (!user) return Promise.resolve(null);
  return new Promise((resolve) => {
    user.getSession((err, session) => resolve(err || !session?.isValid() ? null : session.getIdToken().getJwtToken()));
  });
}

export function signOut() {
  if (config.mode === 'local') { localStorage.removeItem(LOCAL_KEY); return; }
  userPool().getCurrentUser()?.signOut();
}
