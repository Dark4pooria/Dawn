// The picture: the sun comes up as the work gets done.
using System;
using System.Linq;
using System.Windows;
using System.Windows.Media;

namespace DawnSetup
{
    class Sunrise : FrameworkElement
    {
        /// <summary>How far the sun is up: 0 is night, 1 is the half sun of Dawn's icon.</summary>
        public static readonly DependencyProperty ShownProperty = DependencyProperty.Register("Shown", typeof(double), typeof(Sunrise),
            new FrameworkPropertyMetadata(1.0, FrameworkPropertyMetadataOptions.AffectsRender));

        // The sky from top to horizon, at night and at dawn.
        static readonly int[] Night = { 0x121115, 0x17161d, 0x1d1b26, 0x242030 };
        static readonly int[] Day = { 0x23263a, 0x54425f, 0xa35f63, 0xf3a071 };
        const double Radius = 58;

        static Color Mix(int from, int to, double t, byte solid = 255)
        {
            Func<int, byte> part = shift => (byte)((from >> shift & 255) * (1 - t) + (to >> shift & 255) * t);
            return Color.FromArgb(solid, part(16), part(8), part(0));
        }

        static Geometry Hill(double width, double height, double left, double middle, double right)
        {
            var figure = new PathFigure { StartPoint = new Point(0, height), IsClosed = true };
            figure.Segments.Add(new LineSegment(new Point(0, left), false));
            figure.Segments.Add(new BezierSegment(new Point(width * .3, middle), new Point(width * .62, middle), new Point(width, right), false));
            figure.Segments.Add(new LineSegment(new Point(width, height), false));
            return new PathGeometry(new[] { figure });
        }

        static GradientStop Glow(double up, double strength, double at)
        {
            return new GradientStop(Mix(0xffb27a, 0xffd2a0, up, (byte)((40 + 150 * up) * strength)), at);
        }

        protected override void OnRender(DrawingContext screen)
        {
            double width = ActualWidth, height = ActualHeight, up = Math.Max(0, Math.Min(1, (double)GetValue(ShownProperty)));
            if (width < 1 || height < 1) return;
            double horizon = height - 64;
            var middle = new Point(width / 2, horizon + 6 + (Radius + 14) * (1 - up));
            screen.PushClip(new RectangleGeometry(new Rect(0, 0, width, height)));

            var sky = new GradientStopCollection(Night.Zip(Day, (n, d) => Mix(n, d, up)).Select((c, i) => new GradientStop(c, i / 3.0)));
            screen.DrawRectangle(new LinearGradientBrush(sky, 90), null, new Rect(0, 0, width, horizon + 24));

            var random = new Random(5); // the same stars every time
            for (int i = 0; i < 70; i++)
            {
                double x = random.NextDouble() * width, y = random.NextDouble() * horizon * .8, size = .5 + random.NextDouble() * .8, light = .25 + random.NextDouble() * .6;
                screen.DrawEllipse(new SolidColorBrush(Color.FromArgb((byte)(255 * light * Math.Pow(1 - up, 1.5)), 255, 255, 255)), null, new Point(x, y), size, size);
            }

            var glow = new RadialGradientBrush(new GradientStopCollection
                { Glow(up, 1, 0), Glow(up, .5, .35), Glow(up, .14, .7), Glow(up, 0, 1) });
            screen.DrawEllipse(glow, null, middle, 330, 210);
            screen.DrawEllipse(new LinearGradientBrush(Color.FromRgb(0xff, 0xe2, 0xb0), Color.FromRgb(0xff, 0x9e, 0x7a), 90), null, middle, Radius, Radius);

            screen.DrawGeometry(new SolidColorBrush(Mix(0x19181e, 0x4a3547, up)), null, Hill(width, height, horizon - 8, horizon + 26, horizon - 26));
            screen.DrawGeometry(new SolidColorBrush(Mix(0x151418, 0x2a2229, up)), null, Hill(width, height, horizon + 30, horizon + 8, horizon + 36));
            screen.Pop();
        }
    }
}
