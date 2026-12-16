group "default" {
  targets = ["png-seed-filter"]
}

target "png-seed-filter" {
  context    = ".."
  dockerfile = "oss-crs/Dockerfile"
  tags       = ["local/png-seed-filter:0.1.0"]
}
