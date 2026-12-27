CREATE TABLE `links` (
 `viewer` text PRIMARY KEY NOT NULL,
 `code` text,
 `sender` text,
 `expires` integer NOT NULL,
 `received` integer,
 `sample` text,
 `head_since` integer,
 `final_since` integer
);
--> statement-breakpoint
CREATE UNIQUE INDEX `code_idx` ON `links` (`code`);
--> statement-breakpoint
CREATE UNIQUE INDEX `sender_idx` ON `links` (`sender`);
--> statement-breakpoint
CREATE INDEX `expires_idx` ON `links` (`expires`);
