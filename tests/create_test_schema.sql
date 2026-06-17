-- Create test schema for safe testing
-- This schema is isolated from production data

-- Drop test schema if exists (careful!)
-- DROP SCHEMA IF EXISTS test_clustering_article CASCADE;

-- Create test schema
CREATE SCHEMA IF NOT EXISTS test_clustering_article;

-- Set search path to test schema
SET search_path TO test_clustering_article;

-- Create groups table
CREATE TABLE IF NOT EXISTS groups (
    id BIGINT PRIMARY KEY,
    name TEXT,
    screen_name TEXT,
    type TEXT,
    is_closed SMALLINT,
    deactivated TEXT,
    members_count INT,
    description TEXT,
    status TEXT,
    site TEXT,
    verified BOOLEAN,
    age_limits SMALLINT,
    city_id INT,
    country_id INT,
    start_date DATE,
    market_enabled BOOLEAN,
    counters_photos INT,
    counters_videos INT,
    counters_topics INT,
    counters_docs INT,
    cover_url TEXT,
    photo_max_url TEXT,
    scraped_at TIMESTAMP
);

-- Create users table
CREATE TABLE IF NOT EXISTS users (
    id BIGINT PRIMARY KEY,
    first_name TEXT,
    last_name TEXT,
    maiden_name TEXT,
    domain TEXT,
    sex SMALLINT,
    bdate TEXT,
    city_id INT,
    country_id INT,
    home_town TEXT,
    relation SMALLINT,
    relation_partner_id BIGINT,
    about TEXT,
    activities TEXT,
    interests TEXT,
    music TEXT,
    movies TEXT,
    tv TEXT,
    books TEXT,
    games TEXT,
    quotes TEXT,
    personal_political SMALLINT,
    personal_alcohol SMALLINT,
    personal_smoking SMALLINT,
    personal_religion TEXT,
    personal_people_main SMALLINT,
    personal_life_main SMALLINT,
    occupation_type TEXT,
    occupation_name TEXT,
    site TEXT,
    status TEXT,
    verified BOOLEAN,
    followers_count INT,
    friends_count INT,
    pages_count INT,
    last_seen TIMESTAMP,
    platform INT,
    photo_max_url TEXT,
    is_closed BOOLEAN,
    deactivated TEXT,
    career_json JSONB,
    universities_json JSONB,
    schools_json JSONB,
    relatives_json JSONB,
    scraped_at TIMESTAMP
);

-- Create subscriptions table
CREATE TABLE IF NOT EXISTS subscriptions (
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    group_id BIGINT REFERENCES groups(id) ON DELETE CASCADE,
    scraped_at TIMESTAMP,
    PRIMARY KEY (user_id, group_id)
);

-- Create posts table
CREATE TABLE IF NOT EXISTS posts (
    id BIGINT,
    owner_id BIGINT,
    owner_type TEXT,
    from_id BIGINT,
    text TEXT,
    date TIMESTAMP,
    post_type TEXT,
    is_pinned BOOLEAN,
    marked_as_ads BOOLEAN,
    likes_count INT,
    views_count INT,
    reposts_count INT,
    comments_count INT,
    is_copy BOOLEAN,
    copy_owner_id BIGINT,
    copy_post_id BIGINT,
    copy_text TEXT,
    has_photo BOOLEAN,
    has_video BOOLEAN,
    has_audio BOOLEAN,
    has_link BOOLEAN,
    photo_urls TEXT,
    video_urls TEXT,
    attachments JSONB,
    scraped_at TIMESTAMP,
    PRIMARY KEY (owner_id, id)
);

-- Create comments table
CREATE TABLE IF NOT EXISTS comments (
    id BIGINT PRIMARY KEY,
    owner_id BIGINT,
    post_id BIGINT,
    from_id BIGINT,
    text TEXT,
    date TIMESTAMP,
    reply_to_user BIGINT,
    reply_to_comment BIGINT,
    likes_count INT,
    scraped_at TIMESTAMP
);

-- Create indexes for better performance
CREATE INDEX IF NOT EXISTS idx_users_closed ON users(is_closed);
CREATE INDEX IF NOT EXISTS idx_users_deactivated ON users(deactivated);
CREATE INDEX IF NOT EXISTS idx_posts_date ON posts(date);
CREATE INDEX IF NOT EXISTS idx_posts_owner ON posts(owner_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_user ON subscriptions(user_id);
CREATE INDEX IF NOT EXISTS idx_subscriptions_group ON subscriptions(group_id);

-- Success message
SELECT 'Test schema created successfully!' as status;
