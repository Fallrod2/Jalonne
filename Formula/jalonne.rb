class Jalonne < Formula
  desc "Inspect Git submissions and resume local workspaces"
  homepage "https://github.com/Fallrod2/Jalonne"
  url "https://github.com/Fallrod2/Jalonne/releases/download/v0.3.0/jalonne-0.3.0-source.tar.gz"
  sha256 "5513b48dfb0464bd61403a003db28472ed315288308d7ff24c3396d747c2cf39"
  license "MIT"

  depends_on "git"

  def install
    system "make", "install", "PREFIX=#{prefix}"
  end

  test do
    assert_match version.to_s, shell_output("#{bin}/j --version")
    assert_match "JALONNE", shell_output("#{bin}/j --plain")
  end
end
