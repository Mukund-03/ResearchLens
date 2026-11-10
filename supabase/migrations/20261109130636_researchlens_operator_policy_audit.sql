-- Operator can set restricted-login passwords and audit SET ROLE policies.
-- Runtime roles never receive membership in postgres or other privileged roles.
-- PostgreSQL already gives the role creator ADMIN with INHERIT/SET disabled.
grant researchlens_api, researchlens_worker to postgres with set true;
