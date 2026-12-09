-- =====================================================================
-- PyDahua Biometric Fleet & Attendance Manager - Microsoft SQL Server DDL
-- Compatible with SQL Server 2019 / 2022 / Azure SQL
-- =====================================================================

IF NOT EXISTS (SELECT * FROM sys.databases WHERE name = 'PyDahuaBiometric')
BEGIN
    CREATE DATABASE PyDahuaBiometric;
END
GO

USE PyDahuaBiometric;
GO

IF OBJECT_ID('dbo.admin_users', 'U') IS NULL
CREATE TABLE dbo.admin_users (
    id INT IDENTITY(1,1) PRIMARY KEY,
    username NVARCHAR(100) NOT NULL UNIQUE,
    password_hash NVARCHAR(255) NOT NULL,
    full_name NVARCHAR(150) NULL,
    role NVARCHAR(30) NOT NULL DEFAULT 'superadmin', -- superadmin | operator | viewer
    is_active BIT NOT NULL DEFAULT 1,
    last_login_at DATETIME2(0) NULL,
    created_at DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID('dbo.devices', 'U') IS NULL
CREATE TABLE dbo.devices (
    id INT IDENTITY(1,1) PRIMARY KEY,
    name NVARCHAR(150) NOT NULL,
    branch_name NVARCHAR(150) NULL,
    protocol NVARCHAR(10) NOT NULL DEFAULT 'http',
    ip_address NVARCHAR(255) NOT NULL,
    port INT NOT NULL DEFAULT 80,
    username NVARCHAR(100) NOT NULL DEFAULT 'admin',
    encrypted_password NVARCHAR(500) NOT NULL,
    serial_number NVARCHAR(120) NULL,
    device_type NVARCHAR(120) NULL,
    hardware_version NVARCHAR(120) NULL,
    is_enabled BIT NOT NULL DEFAULT 1,
    poll_interval_sec INT NOT NULL DEFAULT 120,
    is_online BIT NOT NULL DEFAULT 0,
    last_heartbeat_at DATETIME2(0) NULL,
    heartbeat_latency_ms INT NULL,
    clock_drift_sec INT NULL,
    last_punch_sync_at DATETIME2(0) NULL,
    last_punch_sync_count INT NOT NULL DEFAULT 0,
    last_record_cursor_at DATETIME2(0) NULL,
    last_error NVARCHAR(1000) NULL,
    created_at DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME(),
    updated_at DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID('dbo.attendance_punches', 'U') IS NULL
CREATE TABLE dbo.attendance_punches (
    id BIGINT IDENTITY(1,1) PRIMARY KEY,
    device_id INT NOT NULL REFERENCES dbo.devices(id) ON DELETE CASCADE,
    serial_number NVARCHAR(120) NULL,
    user_id NVARCHAR(100) NULL,
    card_no NVARCHAR(100) NOT NULL,
    card_name NVARCHAR(200) NULL,
    punch_time DATETIME2(0) NOT NULL,
    attendance_state NVARCHAR(50) NOT NULL DEFAULT 'CheckIn',
    verify_method NVARCHAR(50) NULL,
    door_no NVARCHAR(20) NULL,
    raw_payload NVARCHAR(MAX) NULL,
    synced_at DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

-- Deduplication Index with IGNORE_DUP_KEY for resilient overlapping sync windows
IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_attendance_punches_dedup' AND object_id = OBJECT_ID('dbo.attendance_punches'))
CREATE UNIQUE NONCLUSTERED INDEX IX_attendance_punches_dedup
ON dbo.attendance_punches (device_id, card_no, punch_time, attendance_state)
WITH (IGNORE_DUP_KEY = ON);
GO

IF NOT EXISTS (SELECT * FROM sys.indexes WHERE name = 'IX_attendance_punches_time' AND object_id = OBJECT_ID('dbo.attendance_punches'))
CREATE NONCLUSTERED INDEX IX_attendance_punches_time
ON dbo.attendance_punches (punch_time DESC, card_no);
GO

IF OBJECT_ID('dbo.device_employees', 'U') IS NULL
CREATE TABLE dbo.device_employees (
    id INT IDENTITY(1,1) PRIMARY KEY,
    user_id NVARCHAR(100) NOT NULL UNIQUE,
    card_name NVARCHAR(200) NOT NULL,
    card_no NVARCHAR(100) NOT NULL,
    pin_password NVARCHAR(100) NULL,
    synced_devices_json NVARCHAR(MAX) NULL,
    updated_at DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID('dbo.device_audit_logs', 'U') IS NULL
CREATE TABLE dbo.device_audit_logs (
    id BIGINT IDENTITY(1,1) PRIMARY KEY,
    device_id INT NULL,
    device_name NVARCHAR(150) NULL,
    actor NVARCHAR(100) NOT NULL DEFAULT 'system',
    operation NVARCHAR(80) NOT NULL,
    status NVARCHAR(30) NOT NULL, -- SUCCESS | ERROR | WARNING
    details NVARCHAR(MAX) NULL,
    created_at DATETIME2(0) NOT NULL DEFAULT SYSUTCDATETIME()
);
GO
