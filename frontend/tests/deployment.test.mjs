import test from 'node:test';
import assert from 'node:assert/strict';
import { loadTs } from './loadTs.mjs';

const { validateBuildEnvironment } = loadTs('../config/environment.ts');
const env = { APP_ENV: 'production', VITE_API_BASE_URL: 'https://api.example', VITE_SUPABASE_URL: 'https://project.supabase.co', VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_fixture' };

test('production frontend builds require public auth values and deployed HTTPS endpoints', () => {
  validateBuildEnvironment(env);
  for (const change of [{ VITE_SUPABASE_URL: '' }, { VITE_API_BASE_URL: 'http://localhost:8000' },
    { VITE_SUPABASE_URL: 'https://user:password@project.supabase.co' }, { VITE_API_BASE_URL: 'https://api.example/path' }]) {
    assert.throws(() => validateBuildEnvironment({ ...env, ...change }));
  }
});

test('secret keys cannot be bundled or echoed by build validation', () => {
  const serviceKey = 'eyJ.' + Buffer.from(JSON.stringify({ role: 'service_role' })).toString('base64url') + '.signature';
  for (const change of [{ VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_secret_private' }, { VITE_SUPABASE_PUBLISHABLE_KEY: serviceKey }, { VITE_GROQ_API_KEY: 'private' }]) {
    assert.throws(() => validateBuildEnvironment({ ...env, ...change }), error => !error.message.includes('private') && !error.message.includes(serviceKey));
  }
});

test('answer sessions remount when document, owner or active revision changes', () => {
  let user = 'user-A';
  const { AskAnswerView } = loadTs('../src/components/workspace/AskAnswerView.tsx', {
    '../../auth/AuthProvider': { useAuth: () => ({ account: { user_id: user } }) },
    '../../api/client': {}, '../../cache/documentCache': {},
  });
  const props = { documentId: 'paper', revisionId: 'revision-1', documentFilename: 'paper.pdf', systemStatus: null };
  const initial = AskAnswerView(props);
  assert.equal(AskAnswerView(props).key, initial.key);
  assert.notEqual(AskAnswerView({ ...props, revisionId: 'revision-2' }).key, initial.key);
  assert.notEqual(AskAnswerView({ ...props, documentId: 'another-paper' }).key, initial.key);
  user = 'user-B';
  assert.notEqual(AskAnswerView(props).key, initial.key);
});
