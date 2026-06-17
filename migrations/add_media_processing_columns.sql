-- Migration: Add media processing columns to posts table
-- Date: 2026-04-06
-- Description: Adds columns for OCR text, photo descriptions, and video transcripts

-- Add photo_ocr column for text extracted from images
ALTER TABLE posts
ADD COLUMN IF NOT EXISTS photo_ocr TEXT;

-- Add photo_descriptions column for AI-generated image descriptions
ALTER TABLE posts
ADD COLUMN IF NOT EXISTS photo_descriptions TEXT;

-- Add video_transcript column for video audio transcription
ALTER TABLE posts
ADD COLUMN IF NOT EXISTS video_transcript TEXT;

-- Create indexes for faster queries on processed/unprocessed posts
CREATE INDEX IF NOT EXISTS idx_posts_photo_ocr ON posts(photo_ocr) WHERE photo_ocr IS NULL;
CREATE INDEX IF NOT EXISTS idx_posts_photo_descriptions ON posts(photo_descriptions) WHERE photo_descriptions IS NULL;
CREATE INDEX IF NOT EXISTS idx_posts_video_transcript ON posts(video_transcript) WHERE video_transcript IS NULL;

-- Success message
SELECT 'Media processing columns added successfully!' as status;
