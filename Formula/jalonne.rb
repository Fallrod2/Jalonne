class Jalonne < Formula
  desc "Inspect Git submissions and resume local workspaces"
  homepage "https://github.com/Fallrod2/Jalonne"
  url "https://github.com/Fallrod2/Jalonne/releases/download/v0.8.1/jalonne-0.8.1-source.tar.gz"
  sha256 "23c12b4545a4adfb6d09e643de3c8b8b348abd4c9b26c31a296d60d884970fed"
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
