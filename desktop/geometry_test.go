package main

import "testing"

func TestQuarterScreenGeometry(t *testing.T) {
	tests := []struct {
		left, top, w, h int
		expected        desktopGeometry
	}{
		{0, 0, 1920, 1080, desktopGeometry{480, 270, 960, 540}},
		{0, 40, 2560, 1400, desktopGeometry{640, 390, 1280, 700}},
		{0, 0, 1366, 768, desktopGeometry{333, 169, 700, 430}},
		{100, 30, 800, 600, desktopGeometry{150, 115, 700, 430}},
	}
	for _, tt := range tests {
		got := quarterScreenGeometry(tt.left, tt.top, tt.w, tt.h)
		if got != tt.expected {
			t.Errorf("geometry(%d,%d,%d,%d) got %+v, expected %+v", tt.left, tt.top, tt.w, tt.h, got, tt.expected)
		}
	}
}

func TestQuarterScreenIsInsideWorkArea(t *testing.T) {
	for _, wh := range [][2]int{{1280, 720}, {1920, 1080}, {2560, 1440}, {700, 500}} {
		got := quarterScreenGeometry(12, 16, wh[0], wh[1])
		if got.X < 12 || got.Y < 16 || got.X+got.Width > 12+wh[0] || got.Y+got.Height > 16+wh[1] {
			t.Fatalf("not contained in desktop work area: %+v", got)
		}
	}
}
