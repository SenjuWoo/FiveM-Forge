using System;
using System.IO;
using System.Linq;
using Microsoft.VisualStudio.TestTools.UnitTesting;
using {{Name}}.Client;
using {{Name}}.Server;

[assembly: Parallelize]

namespace {{Name}}.Tests
{
    [TestClass]
    public class RulesTests
    {
        [TestMethod]
        public void A_request_is_accepted_once_and_in_time()
        {
            var invites = new Invites(30);
            Assert.IsTrue(invites.Send(1, 2, 0));
            Assert.IsFalse(invites.Send(1, 2, 10000), "still open");
            Assert.IsFalse(invites.Accept(1, 3, 10000), "somebody else");
            Assert.IsTrue(invites.Accept(1, 2, 10000));
            Assert.IsFalse(invites.Accept(1, 2, 10000), "a second time");

            invites.Send(1, 2, 20000);
            Assert.IsFalse(invites.Accept(1, 2, 50000), "too late");
        }

        [TestMethod]
        public void Requests_end_when_one_of_the_two_leaves()
        {
            var invites = new Invites(30);
            invites.Send(1, 2, 0);
            invites.Send(2, 1, 0);
            invites.Send(3, 4, 0);
            invites.Forget(1);
            Assert.IsFalse(invites.Accept(1, 2, 1));
            Assert.IsFalse(invites.Accept(2, 1, 1));
            Assert.IsTrue(invites.Accept(3, 4, 1));
        }

        [TestMethod]
        public void The_limit_fills_up_again_with_time()
        {
            var limit = new RateLimit(1, 2);
            CollectionAssert.AreEqual(new[] { true, true, false }, Enumerable.Range(0, 3).Select(_ => limit.Allow(7, 0)).ToArray());
            Assert.IsTrue(limit.Allow(8, 0));
            Assert.IsTrue(limit.Allow(7, 1000));
            Assert.IsFalse(limit.Allow(7, 1000));
        }

        [TestMethod]
        public void Only_whole_numbers_in_range_are_player_ids()
        {
            Assert.AreEqual(12, Input.PlayerId(12));
            Assert.AreEqual(12, Input.PlayerId(12L));
            Assert.AreEqual(12, Input.PlayerId("12"));
            foreach (var junk in new object?[] { null, 0, -1, 65536, 1.0, double.NaN, "abc", "1.5", "", ulong.MaxValue, true, new object() })
            {
                Assert.IsNull(Input.PlayerId(junk), $"{junk}");
            }
        }

        [TestMethod]
        public void Every_language_has_every_text_with_the_same_values()
        {
            var folder = Path.Combine(AppContext.BaseDirectory, "locales");
            string[] Lines(string file) => File.ReadAllLines(file).Where(line => line.Contains('=')).ToArray();
            string Shape(string line) => line.Split('=')[0].Trim() + new string(line.Where(c => c == '{').ToArray());
            var english = Lines(Path.Combine(folder, "en.txt")).Select(Shape).ToArray();
            foreach (var file in Directory.GetFiles(folder)) CollectionAssert.AreEquivalent(english, Lines(file).Select(Shape).ToArray(), file);
        }

        [TestMethod]
        public void A_missing_text_or_language_falls_back()
        {
            var texts = new Texts("xx", language => language == "en" ? "hello = Hello {0}\r\n" : null);
            Assert.AreEqual("Hello you", texts.Get("hello", "you"));
            Assert.AreEqual("other", texts.Get("other"));
        }
    }
}
