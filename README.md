# 冗余文件选择器

Lenor

## 使用逻辑

搭配冗余文件扫描器使用，冗余文件扫描器将扫描结果保存于csv文件中，每一行代表一个冗余文件组。路径由base64编码。

## 1. File Grouping
- The user selects a CSV file.
- Each row represents a group of related files.
- Each cell in the row is a file path (Base64 encoded).

## 2. Size Filtering
- In each group, only the largest files (difference ≤ 10 KB) are kept.
- Smaller files are deleted.

## 3. Smart Filtering
- The program tracks how often files from each folder appear and are kept.
- If one folder:
  - Appears 5 times or more,
  - Has a keep ratio ≥ 95%,
  - While all other eligible folders have keep ratios < 40%,
  Then only files from that folder are kept; others are deleted.

## 4. Manual Selection
- If multiple files remain:
  - A window appears showing up to 9 files.
  - The user presses 1–9 to select one to keep, or 0 to keep all.
  - Invalid input triggers a warning to choose again.

## 5. Deletion and Logging
- Deleted files are removed from the disk.
- Two logs are saved in the same folder as the CSV:
  - **kept.csv** — Base64 paths of kept files.
  - **deleted.csv** — Real paths and reasons for deletion.

## 6. Completion
- When processing finishes, a message box shows the location of the log files.