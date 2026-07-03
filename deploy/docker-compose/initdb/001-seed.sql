-- Demo data for the reference agent task: "summarize yesterday's signups".
CREATE TABLE signups (
    id         serial PRIMARY KEY,
    email      text        NOT NULL,
    plan       text        NOT NULL DEFAULT 'free',
    created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO signups (email, plan, created_at) VALUES
    ('ada@example.com',    'free', now() - interval '26 hours'),
    ('grace@example.com',  'pro',  now() - interval '30 hours'),
    ('edsger@example.com', 'free', now() - interval '20 hours'),
    ('barbara@example.com','pro',  now() - interval '3 hours'),
    ('alan@example.com',   'free', now() - interval '45 hours');
